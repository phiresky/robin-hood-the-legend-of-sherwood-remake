//! Transport-independent framing and client admission decisions.
//!
//! Adapters own streams, deadlines and cancellation. This core owns byte limits,
//! message ordering and authenticated metadata checks; it never emits simulation
//! events or acknowledges content before the adapter has prepared it.
//!
//! Ordinary gameplay delivery is shared in `client_gameplay`; the in-session
//! state machine lives in `client_session`.

use super::{
    FramingError, InboundFramePolicy, MultiplayerError, MultiplayerSessionId, NetFrameClass,
    NetMsg, decode_msg, encode_msg, net_frame_class,
};
use robin_engine::{engine::SimConfig, multiplayer::DistributedModOffer, player_command::PlayerId};
use serde::{Deserialize, Serialize};

#[cfg(test)]
mod tests {
    use super::*;

    fn offer() -> DistributedModOffer {
        DistributedModOffer {
            schema_version: 1,
            full_mod_sha256: [1; 32],
            spellforge_package_sha256: None,
            spellforge_vm_abi: None,
            encoded_bytes: 1,
            mission_basename: "Mission".into(),
            mission_rhm_entry: "Data/Levels/Mission.rhm".into(),
            map_filename: "Mission".into(),
            title: "Mission".into(),
            claimed_author: "Author".into(),
            version: "1".into(),
            source_url: "https://example.invalid".into(),
            license: "CC0-1.0".into(),
            host_endpoint_id: "endpoint-key".into(),
        }
    }

    #[cfg_attr(not(target_arch = "wasm32"), test)]
    #[cfg_attr(target_arch = "wasm32", wasm_bindgen_test::wasm_bindgen_test)]
    fn session_publication_is_complete_for_both_speech_authorities() {
        let HandshakeAction::Welcome(mut welcome) =
            ClientHandshake::new("endpoint-key".into(), None)
                .receive(Some(welcome()))
                .unwrap()
        else {
            panic!("expected Welcome")
        };
        for locale in [None, Some("eng".to_owned())] {
            let mut published: Option<ClientSessionMetadata> = None;
            assert!(
                published.is_none(),
                "pending is not base-installation timing"
            );
            welcome.speech_timing_locale = locale.clone();
            let content = offer();
            published =
                Some(ClientSessionMetadata::from_welcome(&welcome, Some(content.clone())).unwrap());
            let session = published.unwrap();
            assert_eq!(session.seat, welcome.seat);
            assert_eq!(session.session_id, welcome.session_id);
            assert_eq!(session.mission_id, welcome.mission_id);
            assert_eq!(session.mission_seed, welcome.mission_seed);
            assert_eq!(session.sim_config, welcome.sim_config);
            assert_eq!(session.speech_timing_locale, locale);
            assert_eq!(session.admitted_content.as_ref(), Some(&content));
        }
    }

    #[cfg_attr(not(target_arch = "wasm32"), test)]
    #[cfg_attr(target_arch = "wasm32", wasm_bindgen_test::wasm_bindgen_test)]
    fn session_publication_rejects_content_for_another_mission() {
        let HandshakeAction::Welcome(welcome) = ClientHandshake::new("endpoint-key".into(), None)
            .receive(Some(welcome()))
            .unwrap()
        else {
            panic!("expected Welcome")
        };
        let mut content = offer();
        content.mission_basename = "OtherMission".into();
        assert!(ClientSessionMetadata::from_welcome(&welcome, Some(content)).is_err());
        assert!(ClientSessionMetadata::from_welcome(&welcome, None).is_ok());
    }

    fn welcome() -> NetMsg {
        NetMsg::Welcome {
            your_seat: PlayerId(1),
            mission_id: "Mission".into(),
            mission_seed: 7,
            sim_config: SimConfig::default(),
            speech_timing_locale: Some("eng".into()),
            session_id: MultiplayerSessionId([2; 32]),
            host_nickname: "Host".into(),
        }
    }

    #[cfg_attr(not(target_arch = "wasm32"), test)]
    #[cfg_attr(target_arch = "wasm32", wasm_bindgen_test::wasm_bindgen_test)]
    fn every_direction_checks_exact_limit_before_allocation() {
        for policy in [
            InboundFramePolicy::ClientHello,
            InboundFramePolicy::ClientToServer,
            InboundFramePolicy::ServerToClient,
        ] {
            for class in [
                NetFrameClass::Control,
                NetFrameClass::Input,
                NetFrameClass::Snapshot,
                NetFrameClass::Content,
            ] {
                let mut header = [0; 5];
                header[0] = class as u8;
                match policy.limit(class) {
                    Some(limit) => {
                        header[1..].copy_from_slice(&(limit as u32).to_le_bytes());
                        assert_eq!(decode_header(header, policy).unwrap(), (class, limit));
                        header[1..].copy_from_slice(&((limit + 1) as u32).to_le_bytes());
                        assert!(decode_header(header, policy).is_err());
                    }
                    None => assert!(decode_header(header, policy).is_err()),
                }
            }
            assert!(decode_header([255, 0, 0, 0, 0], policy).is_err());
        }
    }

    #[cfg_attr(not(target_arch = "wasm32"), test)]
    #[cfg_attr(target_arch = "wasm32", wasm_bindgen_test::wasm_bindgen_test)]
    fn frame_codec_preserves_wire_bytes_and_rejects_misclassification() {
        let message = welcome();
        let (header, bytes) = encode_frame(&message).unwrap();
        assert_eq!(bytes, encode_msg(&message));
        assert_eq!(header[0], NetFrameClass::Control as u8);
        assert_eq!(&header[1..], &(bytes.len() as u32).to_le_bytes());
        let (class, length) = decode_header(header, InboundFramePolicy::ServerToClient).unwrap();
        assert_eq!(length, bytes.len());
        assert_eq!(encode_msg(&decode_body(class, &bytes).unwrap()), bytes);
        assert!(decode_body(NetFrameClass::Input, &bytes).is_err());
        assert!(decode_body(class, &bytes[..bytes.len() - 1]).is_err());
        assert!(decode_body(class, &[]).is_err());
    }

    #[cfg_attr(not(target_arch = "wasm32"), test)]
    #[cfg_attr(target_arch = "wasm32", wasm_bindgen_test::wasm_bindgen_test)]
    fn shared_native_and_browser_content_admission_trace() {
        // The only prelude policy difference is the signed browser invitation.
        for expected in [None, Some(MultiplayerSessionId([2; 32]))] {
            let mut state = ClientHandshake::new("endpoint-key".into(), expected);
            assert!(matches!(
                state
                    .receive(Some(NetMsg::ContentOffer { offer: offer() }))
                    .unwrap(),
                HandshakeAction::PrepareContent(_)
            ));
            assert_eq!(state.phase, HandshakePhase::ContentPending);
            state.content_ready().unwrap();
            assert!(matches!(
                state.receive(Some(welcome())).unwrap(),
                HandshakeAction::Welcome(_)
            ));
            assert_eq!(state.phase, HandshakePhase::Complete);
            assert!(
                state.receive(Some(welcome())).is_err(),
                "late Welcome must not readmit"
            );
        }
    }

    #[cfg_attr(not(target_arch = "wasm32"), test)]
    #[cfg_attr(target_arch = "wasm32", wasm_bindgen_test::wasm_bindgen_test)]
    fn prelude_rejects_reordered_closed_and_late_events() {
        for expected in [None, Some(MultiplayerSessionId([2; 32]))] {
            for unexpected in [
                None,
                Some(NetMsg::Note("too early".into())),
                Some(NetMsg::Reject {
                    reason: "denied".into(),
                }),
            ] {
                let mut state = ClientHandshake::new("endpoint-key".into(), expected);
                assert!(state.receive(unexpected).is_err());
                assert!(
                    state.receive(Some(welcome())).is_err(),
                    "failure is terminal"
                );
            }
            let mut state = ClientHandshake::new("endpoint-key".into(), expected);
            assert!(state.content_ready().is_err());
            assert!(state.receive(Some(welcome())).is_err());
            let mut state = ClientHandshake::new("endpoint-key".into(), expected);
            state
                .receive(Some(NetMsg::ContentOffer { offer: offer() }))
                .unwrap();
            assert!(
                state.receive(Some(welcome())).is_err(),
                "Welcome cannot bypass content readiness"
            );
            let mut state = ClientHandshake::new("endpoint-key".into(), expected);
            state
                .receive(Some(NetMsg::ContentOffer { offer: offer() }))
                .unwrap();
            state.content_ready().unwrap();
            assert!(
                state
                    .receive(Some(NetMsg::ContentOffer { offer: offer() }))
                    .is_err(),
                "a second offer cannot replace mounted content"
            );
        }
    }

    #[cfg_attr(not(target_arch = "wasm32"), test)]
    #[cfg_attr(target_arch = "wasm32", wasm_bindgen_test::wasm_bindgen_test)]
    fn authenticated_host_and_signed_invitation_checks_survive_content_phase() {
        let mut state = ClientHandshake::new("other-endpoint".into(), None);
        assert!(
            state
                .receive(Some(NetMsg::ContentOffer { offer: offer() }))
                .is_err()
        );
        let mut invalid = offer();
        invalid.encoded_bytes = 0;
        let mut state = ClientHandshake::new("endpoint-key".into(), None);
        assert!(
            state
                .receive(Some(NetMsg::ContentOffer { offer: invalid }))
                .is_err()
        );
        for content in [false, true] {
            let mut state =
                ClientHandshake::new("endpoint-key".into(), Some(MultiplayerSessionId([3; 32])));
            if content {
                state
                    .receive(Some(NetMsg::ContentOffer { offer: offer() }))
                    .unwrap();
                state.content_ready().unwrap();
            }
            assert!(state.receive(Some(welcome())).is_err());
        }
    }

    #[cfg_attr(not(target_arch = "wasm32"), test)]
    #[cfg_attr(target_arch = "wasm32", wasm_bindgen_test::wasm_bindgen_test)]
    fn reconnect_requires_exact_offer_not_just_same_content_hash() {
        let admitted = offer();
        assert!(validate_reconnect_content(None, None).is_ok());
        assert!(validate_reconnect_content(Some(&admitted), Some(&admitted)).is_ok());
        assert!(validate_reconnect_content(None, Some(&admitted)).is_err());
        assert!(validate_reconnect_content(Some(&admitted), None).is_err());
        let mut changed = admitted.clone();
        changed.title.push('!');
        assert!(validate_reconnect_content(Some(&changed), Some(&admitted)).is_err());
        changed = admitted.clone();
        changed.full_mod_sha256 = [9; 32];
        assert!(validate_reconnect_content(Some(&changed), Some(&admitted)).is_err());
    }

    #[cfg_attr(not(target_arch = "wasm32"), test)]
    #[cfg_attr(target_arch = "wasm32", wasm_bindgen_test::wasm_bindgen_test)]
    fn reconnect_accepts_campaign_handoff_and_initial_seed_publication() {
        let HandshakeAction::Welcome(mut expected) =
            ClientHandshake::new("endpoint-key".into(), None)
                .receive(Some(welcome()))
                .unwrap()
        else {
            panic!("expected Welcome")
        };
        expected.mission_seed = 0;
        let mut next = expected.clone();
        next.mission_seed = 42;
        let check = |old: &WelcomeData, new: &WelcomeData| {
            validate_reconnect_state(old.reconnect_identity(), new.reconnect_identity())
        };
        assert!(check(&expected, &next).is_ok());
        next.mission_id = "Sherwood".into();
        assert!(check(&expected, &next).is_err());
        expected.sim_config.coop.campaign = true;
        next.sim_config = expected.sim_config;
        expected.mission_seed = 7;
        assert!(check(&expected, &next).is_ok());
        next.seat = PlayerId(2);
        assert!(check(&expected, &next).is_err());
        next.seat = expected.seat;
        next.session_id = MultiplayerSessionId([3; 32]);
        assert!(check(&expected, &next).is_err());
        next.session_id = expected.session_id;
        next.mission_id = "../Sherwood".into();
        assert!(check(&expected, &next).is_err());
    }

    #[cfg_attr(not(target_arch = "wasm32"), test)]
    #[cfg_attr(target_arch = "wasm32", wasm_bindgen_test::wasm_bindgen_test)]
    fn reconnect_rejects_each_authoritative_metadata_change() {
        let HandshakeAction::Welcome(expected) = ClientHandshake::new("endpoint-key".into(), None)
            .receive(Some(welcome()))
            .unwrap()
        else {
            panic!("expected Welcome")
        };
        let check = |actual: &WelcomeData| {
            validate_reconnect_state(expected.reconnect_identity(), actual.reconnect_identity())
        };
        assert!(check(&expected).is_ok());
        for field in 0..6 {
            let mut actual = expected.clone();
            match field {
                0 => actual.seat = PlayerId(2),
                1 => actual.mission_id.push('!'),
                2 => actual.mission_seed += 1,
                3 => actual.sim_config.fog_of_war = !actual.sim_config.fog_of_war,
                4 => actual.speech_timing_locale = None,
                5 => actual.session_id = MultiplayerSessionId([3; 32]),
                _ => unreachable!(),
            }
            assert!(check(&actual).is_err(), "metadata field {field}");
        }
    }
}

pub(super) fn encode_frame(message: &NetMsg) -> Result<([u8; 5], Vec<u8>), FramingError> {
    let bytes = encode_msg(message);
    let class = net_frame_class(message);
    if bytes.len() > class.absolute_limit() {
        return Err(FramingError::OutboundTooLarge {
            class,
            len: bytes.len(),
            limit: class.absolute_limit(),
        });
    }
    let len = u32::try_from(bytes.len()).map_err(|_| FramingError::OutboundExceedsU32)?;
    let mut header = [0; 5];
    header[0] = class as u8;
    header[1..].copy_from_slice(&len.to_le_bytes());
    Ok((header, bytes))
}

/// Must be called before allocating a body, on both transport implementations.
pub(super) fn decode_header(
    header: [u8; 5],
    policy: InboundFramePolicy,
) -> Result<(NetFrameClass, usize), FramingError> {
    let class = NetFrameClass::from_byte(header[0])?;
    let len = u32::from_le_bytes(header[1..].try_into().expect("four-byte frame length")) as usize;
    let limit = policy
        .limit(class)
        .ok_or(FramingError::ClassNotAllowed { policy, class })?;
    if len > limit {
        return Err(FramingError::InboundTooLarge {
            class,
            len,
            limit,
            policy,
        });
    }
    Ok((class, len))
}

pub(super) fn decode_body(class: NetFrameClass, bytes: &[u8]) -> Result<NetMsg, FramingError> {
    let message = decode_msg(bytes).map_err(FramingError::Decode)?;
    if net_frame_class(&message) != class {
        return Err(FramingError::ClassMismatch {
            declared: class,
            decoded: net_frame_class(&message),
        });
    }
    Ok(message)
}

/// Immutable parameters of one client transport, shared by the native (iroh)
/// and browser (relay) adapters: the resolved host endpoint and the display
/// name sent in `Hello`.
#[derive(Debug, Clone, Serialize, Deserialize)]
pub(super) struct ClientConfig {
    pub(super) server_addr: iroh::EndpointAddr,
    pub(super) nickname: String,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub(super) struct WelcomeData {
    pub(super) seat: PlayerId,
    pub(super) mission_id: String,
    pub(super) mission_seed: u64,
    pub(super) sim_config: SimConfig,
    pub(super) speech_timing_locale: Option<String>,
    pub(super) session_id: MultiplayerSessionId,
}

/// One coherent publication of the validated Welcome and admitted content.
/// An absent snapshot means admission is pending; an absent speech locale in
/// a present snapshot authoritatively selects base-installation timing.
/// Reconnects must validate against this identity, not partially replace it.
#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct ClientSessionMetadata {
    pub seat: PlayerId,
    pub mission_id: String,
    pub mission_seed: u64,
    pub sim_config: SimConfig,
    pub speech_timing_locale: Option<String>,
    pub session_id: MultiplayerSessionId,
    pub admitted_content: Option<DistributedModOffer>,
}

impl ClientSessionMetadata {
    pub(super) fn from_welcome(
        welcome: &WelcomeData,
        admitted_content: Option<DistributedModOffer>,
    ) -> Result<Self, MultiplayerError> {
        if let Some(content) = admitted_content.as_ref()
            && content.mission_basename != welcome.mission_id
        {
            return Err(MultiplayerError::ContentMismatch(
                format!(
                    "Welcome mission `{}` differs from admitted content mission `{}`",
                    welcome.mission_id, content.mission_basename
                )
                .into(),
            ));
        }
        Ok(Self {
            seat: welcome.seat,
            mission_id: welcome.mission_id.clone(),
            mission_seed: welcome.mission_seed,
            sim_config: welcome.sim_config,
            speech_timing_locale: welcome.speech_timing_locale.clone(),
            session_id: welcome.session_id,
            admitted_content,
        })
    }
}

#[derive(Debug, Serialize, Deserialize)]
pub(super) enum HandshakeAction {
    Welcome(WelcomeData),
    PrepareContent(DistributedModOffer),
}

#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
enum HandshakePhase {
    Prelude,
    ContentPending,
    Welcome,
    Complete,
    Failed,
}

#[derive(Debug, Serialize, Deserialize)]
pub(super) struct ClientHandshake {
    phase: HandshakePhase,
    authenticated_host: String,
    expected_session: Option<MultiplayerSessionId>,
}

impl ClientHandshake {
    pub(super) fn new(
        authenticated_host: String,
        expected_session: Option<MultiplayerSessionId>,
    ) -> Self {
        Self {
            phase: HandshakePhase::Prelude,
            authenticated_host,
            expected_session,
        }
    }

    /// Advance only after the platform's existing content admission flow has
    /// sent ContentReady. This does not mount content or bypass that flow.
    pub(super) fn content_ready(&mut self) -> Result<(), MultiplayerError> {
        if self.phase != HandshakePhase::ContentPending {
            let phase = self.phase;
            self.phase = HandshakePhase::Failed;
            return Err(MultiplayerError::Handshake(
                format!("content readiness received in {phase:?} handshake phase").into(),
            ));
        }
        self.phase = HandshakePhase::Welcome;
        Ok(())
    }

    pub(super) fn receive(
        &mut self,
        message: Option<NetMsg>,
    ) -> Result<HandshakeAction, MultiplayerError> {
        let result = self.receive_inner(message);
        if result.is_err() {
            self.phase = HandshakePhase::Failed;
        }
        result
    }

    fn receive_inner(
        &mut self,
        message: Option<NetMsg>,
    ) -> Result<HandshakeAction, MultiplayerError> {
        if !matches!(
            self.phase,
            HandshakePhase::Prelude | HandshakePhase::Welcome
        ) {
            return Err(MultiplayerError::Handshake(
                format!("handshake message received in {:?} phase", self.phase).into(),
            ));
        }
        match message {
            Some(NetMsg::Welcome {
                your_seat,
                mission_id,
                mission_seed,
                sim_config,
                speech_timing_locale,
                session_id,
                host_nickname,
            }) => {
                if self
                    .expected_session
                    .is_some_and(|expected| expected != session_id)
                {
                    return Err(MultiplayerError::Invitation(
                        "host Welcome session does not match the signed invitation".into(),
                    ));
                }
                tracing::info!(?your_seat, seed = mission_seed, host = %host_nickname, "received authoritative multiplayer Welcome");
                self.phase = HandshakePhase::Complete;
                Ok(HandshakeAction::Welcome(WelcomeData {
                    seat: your_seat,
                    mission_id,
                    mission_seed,
                    sim_config,
                    speech_timing_locale,
                    session_id,
                }))
            }
            Some(NetMsg::ContentOffer { offer }) if self.phase == HandshakePhase::Prelude => {
                offer.validate().map_err(|error| {
                    MultiplayerError::ContentMismatch(
                        format!("invalid distributed-mod offer: {error}").into(),
                    )
                })?;
                if offer.host_endpoint_id != self.authenticated_host {
                    return Err(MultiplayerError::ContentMismatch(format!(
                        "distributed-mod offer claims host `{}`, but the authenticated iroh endpoint is `{}`",
                        offer.host_endpoint_id, self.authenticated_host
                    ).into()));
                }
                self.phase = HandshakePhase::ContentPending;
                Ok(HandshakeAction::PrepareContent(offer))
            }
            Some(NetMsg::Reject { reason }) => Err(MultiplayerError::HostRejected {
                stage: "connection",
                reason,
            }),
            Some(other) => Err(MultiplayerError::Handshake(
                format!(
                    "unexpected message in {:?} handshake phase: {other:?}",
                    self.phase
                )
                .into(),
            )),
            None => Err(MultiplayerError::Handshake(
                format!("connection closed in {:?} handshake phase", self.phase).into(),
            )),
        }
    }
}

/// Reconnect may skip byte transfer only for the identical mounted offer.
pub(super) fn validate_reconnect_content(
    actual: Option<&DistributedModOffer>,
    admitted: Option<&DistributedModOffer>,
) -> Result<(), MultiplayerError> {
    let message = match (actual, admitted) {
        (None, None) => return Ok(()),
        (Some(actual), Some(expected)) if actual == expected => return Ok(()),
        (Some(actual), Some(expected)) => format!(
            "reconnect host content changed from {} to {}",
            robin_engine::spellforge::hex_hash(&expected.full_mod_sha256),
            robin_engine::spellforge::hex_hash(&actual.full_mod_sha256)
        ),
        (Some(actual), None) => format!(
            "reconnect unexpectedly introduced host content {}",
            robin_engine::spellforge::hex_hash(&actual.full_mod_sha256)
        ),
        (None, Some(expected)) => format!(
            "reconnect omitted previously admitted host content {}",
            robin_engine::spellforge::hex_hash(&expected.full_mod_sha256)
        ),
    };
    Err(MultiplayerError::ContentMismatch(message.into()))
}

/// Session identity and the last host-authored mission context.
#[derive(Debug, Clone)]
pub(super) struct ReconnectIdentity<'a> {
    pub(super) seat: PlayerId,
    pub(super) mission_id: &'a str,
    pub(super) seed: u64,
    pub(super) config: SimConfig,
    pub(super) speech_timing_locale: Option<&'a str>,
    pub(super) session_id: MultiplayerSessionId,
}

#[cfg(test)]
impl WelcomeData {
    /// Borrow the fields evaluated during reconnect admission.
    pub(super) fn reconnect_identity(&self) -> ReconnectIdentity<'_> {
        ReconnectIdentity {
            seat: self.seat,
            mission_id: &self.mission_id,
            seed: self.mission_seed,
            config: self.sim_config,
            speech_timing_locale: self.speech_timing_locale.as_deref(),
            session_id: self.session_id,
        }
    }
}

pub(super) fn validate_reconnect_state(
    expected: ReconnectIdentity<'_>,
    actual: ReconnectIdentity<'_>,
) -> Result<(), MultiplayerError> {
    let ReconnectIdentity {
        seat: expected_seat,
        mission_id: expected_mission_id,
        seed: expected_seed,
        config: expected_config,
        speech_timing_locale: expected_speech_timing_locale,
        session_id: expected_session_id,
    } = expected;
    let ReconnectIdentity {
        seat,
        mission_id,
        seed,
        config,
        speech_timing_locale,
        session_id,
    } = actual;
    // A campaign can move on while its client is offline. A zero seed is
    // also used before the host publishes its first mission's RNG state.
    let campaign_transition = expected_config.coop.campaign && mission_id != expected_mission_id;
    if seat != expected_seat
        || robin_engine::multiplayer::validate_mission_id(mission_id).is_err()
        || (!campaign_transition && mission_id != expected_mission_id)
        || (!campaign_transition && expected_seed != 0 && seed != expected_seed)
        || config != expected_config
        || speech_timing_locale != expected_speech_timing_locale
        || session_id != expected_session_id
    {
        return Err(MultiplayerError::Handshake(format!(
            "reconnect joined incompatible seat {seat:?} mission `{mission_id}` seed {seed} config {config:?} speech timing {speech_timing_locale:?} session {session_id:?}; expected seat {expected_seat:?} mission `{expected_mission_id}` seed {expected_seed} config {expected_config:?} speech timing {expected_speech_timing_locale:?} session {expected_session_id:?}"
        ).into()));
    }
    Ok(())
}
