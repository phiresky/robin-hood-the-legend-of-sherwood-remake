//! Binary level loader for `.rhp` (proto-level) and `.rhm` (mission) files.
//!
//! The game's level data uses a chunk-based binary format:
//! - Each chunk: `[4-byte tag][u32 size (LE)][u32 version (LE)][payload]`
//! - The size field includes the version field (`payload_len = size - 4`)
//! - Chunks can be nested (tracked via a stack)
//!
//! Two file format variants exist (detected at runtime):
//! - **Demo** (`ENABLE_DEMO`): tags like `RHPL`/`RHMI`, lower version numbers
//! - **Fullgame** (`_NEW_LEVELS`): obfuscated tags like `MEUH`/`DUTY`, higher versions

use crate::coordinates::MapPoint;
use crate::human_control::{CombatStance, CommandInterface, DecisionPolicy, MissionRole};
use crate::legacy_io::{LegacyIoError, LegacyReader};
pub use crate::native_mission::NativeMissionSource;
use crate::sbfile::SbFile;
use serde::{Deserialize, Serialize};

// ═══════════════════════════════════════════════════════════════════
//  Errors
// ═══════════════════════════════════════════════════════════════════

#[derive(Debug, thiserror::Error)]
pub enum LevelError {
    #[error(transparent)]
    Legacy(#[from] LegacyIoError),
    #[error("chunk tag mismatch: expected '{expected}', found '{found}'")]
    ChunkTagMismatch { expected: String, found: String },

    #[error("chunk version mismatch in '{tag}': expected {expected}, found {found}")]
    ChunkVersionMismatch {
        tag: String,
        expected: u32,
        found: u32,
    },

    #[error("chunk size mismatch in '{tag}': expected {expected} bytes, read {consumed}")]
    ChunkSizeMismatch {
        tag: String,
        expected: u32,
        consumed: u32,
    },

    #[error("unknown element sub-chunk: '{0}'")]
    UnknownElementChunk(String),

    #[error("file read error: {0}")]
    ReadError(#[from] crate::sbfile::SbFileError),

    #[error("file not found: {0}")]
    FileNotFound(String),

    #[error("unknown level format: file header tag '{0}'")]
    UnknownFormat(String),

    #[error("unsupported mobile-element data: {0}")]
    UnsupportedMobileData(String),

    #[error("unsupported animal chunk with {0} entries")]
    UnsupportedAnimalChunk(u16),
}

// ═══════════════════════════════════════════════════════════════════
//  Level format detection & tag/version tables
// ═══════════════════════════════════════════════════════════════════

/// Level file format variant.
#[derive(
    Debug,
    Clone,
    Copy,
    PartialEq,
    Eq,
    Serialize,
    Deserialize,
    robin_state_hash_derive::StateHash,
    bitcode::Encode,
    bitcode::Decode,
)]
pub enum LevelFormat {
    /// Demo / original release (no `_NEW_LEVELS`).
    Demo,
    /// Fullgame / retail format (`_NEW_LEVELS` defined).
    Fullgame,
}

impl LevelFormat {
    /// Detect format from the first 4 bytes of a proto-level or mission file.
    pub fn detect(tag: &[u8; 4]) -> Result<Self, LevelError> {
        match tag {
            b"RHPL" | b"RHMI" => Ok(Self::Demo),
            b"MEUH" | b"DUTY" => Ok(Self::Fullgame),
            _ => Err(LevelError::UnknownFormat(tag_str(tag))),
        }
    }

    pub fn is_fullgame(self) -> bool {
        matches!(self, Self::Fullgame)
    }

    // ── File-level headers ──────────────────────────────────────
    pub fn proto_tag(self) -> &'static [u8; 4] {
        match self {
            Self::Demo => b"RHPL",
            Self::Fullgame => b"MEUH",
        }
    }
    pub fn mission_tag(self) -> &'static [u8; 4] {
        match self {
            Self::Demo => b"RHMI",
            Self::Fullgame => b"DUTY",
        }
    }
    pub fn file_version(self) -> u32 {
        match self {
            Self::Demo => 1,
            Self::Fullgame => 2,
        }
    }

    // ── Mission chunk tags & versions ───────────────────────────
    pub fn header_tag(self) -> &'static [u8; 4] {
        match self {
            Self::Demo => b"HEAD",
            Self::Fullgame => b"FOOT",
        }
    }
    pub fn header_ver(self) -> u32 {
        match self {
            Self::Demo => 3,
            Self::Fullgame => 4,
        }
    }
    pub fn element_tag(self) -> &'static [u8; 4] {
        match self {
            Self::Demo => b"ELEM",
            Self::Fullgame => b"BOYZ",
        }
    }
    pub fn element_ver(self) -> u32 {
        match self {
            Self::Demo => 2,
            Self::Fullgame => 3,
        }
    }
    pub fn civilian_tag(self) -> &'static [u8; 4] {
        match self {
            Self::Demo => b"CIVI",
            Self::Fullgame => b"OILE",
        }
    }
    pub fn civilian_ver(self) -> u32 {
        match self {
            Self::Demo => 2,
            Self::Fullgame => 3,
        }
    }
    pub fn soldier_tag(self) -> &'static [u8; 4] {
        match self {
            Self::Demo => b"EVIL",
            Self::Fullgame => b"BORG",
        }
    }
    pub fn soldier_ver(self) -> u32 {
        match self {
            Self::Demo => 3,
            Self::Fullgame => 4,
        }
    }
    pub fn beamme_tag(self) -> &'static [u8; 4] {
        match self {
            Self::Demo => b"GOOD",
            Self::Fullgame => b"SCOT",
        }
    }
    pub fn beamme_ver(self) -> u32 {
        match self {
            Self::Demo => 3,
            Self::Fullgame => 4,
        }
    }
    pub fn target_tag(self) -> &'static [u8; 4] {
        match self {
            Self::Demo => b"TGET",
            Self::Fullgame => b"BOOM",
        }
    }
    pub fn target_ver(self) -> u32 {
        match self {
            Self::Demo => 4,
            Self::Fullgame => 5,
        }
    }
    pub fn pc_tag(self) -> &'static [u8; 4] {
        match self {
            Self::Demo => b"PRIS",
            Self::Fullgame => b"TOTO",
        }
    }
    pub fn pc_ver(self) -> u32 {
        match self {
            Self::Demo => 1,
            Self::Fullgame => 2,
        }
    }
    pub fn bonus_tag(self) -> &'static [u8; 4] {
        match self {
            Self::Demo => b"BONU",
            Self::Fullgame => b"ZORG",
        }
    }
    pub fn bonus_ver(self) -> u32 {
        match self {
            Self::Demo => 1,
            Self::Fullgame => 2,
        }
    }
    pub fn scroll_tag(self) -> &'static [u8; 4] {
        match self {
            Self::Demo => b"PARC",
            Self::Fullgame => b"SKRO",
        }
    }
    pub fn scroll_ver(self) -> u32 {
        match self {
            Self::Demo => 3,
            Self::Fullgame => 4,
        }
    }
    pub fn animal_tag(self) -> &'static [u8; 4] {
        match self {
            Self::Demo => b"BETE",
            Self::Fullgame => b"MEOW",
        }
    }

    // ── Proto-level chunk tags & versions ─────────────────────────
    pub fn misc_tag(self) -> &'static [u8; 4] {
        match self {
            Self::Demo => b"MISC",
            Self::Fullgame => b"SPOK",
        }
    }
    pub fn misc_ver(self) -> u32 {
        match self {
            Self::Demo => 2,
            Self::Fullgame => 3,
        }
    }
    pub fn patch_tag(self) -> &'static [u8; 4] {
        match self {
            Self::Demo => b"PAT ",
            Self::Fullgame => b"TUPO",
        }
    }
    pub fn patch_ver(self) -> u32 {
        match self {
            Self::Demo => 2,
            Self::Fullgame => 3,
        }
    }
    pub fn patch2_tag(self) -> &'static [u8; 4] {
        match self {
            Self::Demo => b"PAT ",
            Self::Fullgame => b"POUF",
        }
    }
    pub fn animation_tag(self) -> &'static [u8; 4] {
        match self {
            Self::Demo => b"ANIM",
            Self::Fullgame => b"FLIM",
        }
    }
    pub fn animation_ver(self) -> u32 {
        match self {
            Self::Demo => 1,
            Self::Fullgame => 2,
        }
    }
    pub fn mask_tag(self) -> &'static [u8; 4] {
        match self {
            Self::Demo => b"MASK",
            Self::Fullgame => b"FACE",
        }
    }
    pub fn mask_ver(self) -> u32 {
        match self {
            Self::Demo => 1,
            Self::Fullgame => 2,
        }
    }
    pub fn motion_tag(self) -> &'static [u8; 4] {
        match self {
            Self::Demo => b"MOVE",
            Self::Fullgame => b"STAT",
        }
    }
    pub fn motion_ver(self) -> u32 {
        match self {
            Self::Demo => 1,
            Self::Fullgame => 2,
        }
    }
    pub fn sight_tag(self) -> &'static [u8; 4] {
        match self {
            Self::Demo => b"SGHT",
            Self::Fullgame => b"WOAW",
        }
    }
    pub fn sight_ver(self) -> u32 {
        match self {
            Self::Demo => 2,
            Self::Fullgame => 3,
        }
    }
    pub fn bond_tag(self) -> &'static [u8; 4] {
        match self {
            Self::Demo => b"BOND",
            Self::Fullgame => b"007 ",
        }
    }
    pub fn bond_ver(self) -> u32 {
        match self {
            Self::Demo => 1,
            Self::Fullgame => 2,
        }
    }
    pub fn sound_tag(self) -> &'static [u8; 4] {
        match self {
            Self::Demo => b"SND ",
            Self::Fullgame => b"LOUD",
        }
    }
    pub fn sound_ver(self) -> u32 {
        match self {
            Self::Demo => 1,
            Self::Fullgame => 2,
        }
    }
    pub fn material_tag(self) -> &'static [u8; 4] {
        match self {
            Self::Demo => b"MAT ",
            Self::Fullgame => b"TEXT",
        }
    }
    pub fn material_ver(self) -> u32 {
        match self {
            Self::Demo => 1,
            Self::Fullgame => 2,
        }
    }
    pub fn lift_tag(self) -> &'static [u8; 4] {
        match self {
            Self::Demo => b"LIFT",
            Self::Fullgame => b" AZ ",
        }
    }
    pub fn lift_ver(self) -> u32 {
        match self {
            Self::Demo => 1,
            Self::Fullgame => 2,
        }
    }
    pub fn building_tag(self) -> &'static [u8; 4] {
        match self {
            Self::Demo => b"BUIL",
            Self::Fullgame => b"FARM",
        }
    }
    pub fn building_ver(self) -> u32 {
        match self {
            Self::Demo => 3,
            Self::Fullgame => 4,
        }
    }
    pub fn light_tag(self) -> &'static [u8; 4] {
        match self {
            Self::Demo => b"LZ  ",
            Self::Fullgame => b"DARK",
        }
    }
    pub fn light_ver(self) -> u32 {
        match self {
            Self::Demo => 1,
            Self::Fullgame => 2,
        }
    }
    pub fn jump_tag(self) -> &'static [u8; 4] {
        match self {
            Self::Demo => b"JZ  ",
            Self::Fullgame => b"PPPP",
        }
    }
    pub fn jump_ver(self) -> u32 {
        match self {
            Self::Demo => 3,
            Self::Fullgame => 4,
        }
    }
    pub fn background_tag(self) -> &'static [u8; 4] {
        b"BGND"
    }

    // ── Mission-only chunk tags & versions ──────────────────────────
    pub fn animal_ver(self) -> u32 {
        match self {
            Self::Demo => 1,
            Self::Fullgame => 2,
        }
    }
    pub fn tactic_tag(self) -> &'static [u8; 4] {
        match self {
            Self::Demo => b"AI  ",
            Self::Fullgame => b"HIRN",
        }
    }
    pub fn tactic_ver(self) -> u32 {
        match self {
            Self::Demo => 1,
            Self::Fullgame => 2,
        }
    }
    pub fn mobile_tag(self) -> &'static [u8; 4] {
        match self {
            Self::Demo => b"CART",
            Self::Fullgame => b"TING",
        }
    }
    pub fn mobile_ver(self) -> u32 {
        match self {
            Self::Demo => 2,
            Self::Fullgame => 3,
        }
    }
    pub fn script_tag(self) -> &'static [u8; 4] {
        match self {
            Self::Demo => b"SCRP",
            Self::Fullgame => b"GULP",
        }
    }
    pub fn script_ver(self) -> u32 {
        match self {
            Self::Demo => 1,
            Self::Fullgame => 2,
        }
    }
    pub fn tenant_tag(self) -> &'static [u8; 4] {
        match self {
            Self::Demo => b"GUYS",
            Self::Fullgame => b"CAVE",
        }
    }
    pub fn tenant_ver(self) -> u32 {
        match self {
            Self::Demo => 2,
            Self::Fullgame => 3,
        }
    }
    pub fn path_tag(self) -> &'static [u8; 4] {
        match self {
            Self::Demo => b"PWAY",
            Self::Fullgame => b"RAIL",
        }
    }
    pub fn path_ver(self) -> u32 {
        match self {
            Self::Demo => 2,
            Self::Fullgame => 3,
        }
    }

    // ── AI tactic sub-chunk tags & versions ───────────────────────────
    pub fn reinforcement_tag(self) -> &'static [u8; 4] {
        match self {
            Self::Demo => b"REIN",
            Self::Fullgame => b"POW ",
        }
    }
    pub fn reinforcement_ver(self) -> u32 {
        match self {
            Self::Demo => 1,
            Self::Fullgame => 2,
        }
    }
    pub fn ambush_tag(self) -> &'static [u8; 4] {
        match self {
            Self::Demo => b"AMBU",
            Self::Fullgame => b"BUSH",
        }
    }
    pub fn ambush_ver(self) -> u32 {
        match self {
            Self::Demo => 1,
            Self::Fullgame => 2,
        }
    }
    pub fn search_tag(self) -> &'static [u8; 4] {
        match self {
            Self::Demo => b"SEAR",
            Self::Fullgame => b"HOLE",
        }
    }
    pub fn search_ver(self) -> u32 {
        match self {
            Self::Demo => 1,
            Self::Fullgame => 2,
        }
    }
    pub fn archery_tag(self) -> &'static [u8; 4] {
        match self {
            Self::Demo => b"ARCH",
            Self::Fullgame => b"NLIP",
        }
    }
    pub fn archery_ver(self) -> u32 {
        match self {
            Self::Demo => 1,
            Self::Fullgame => 2,
        }
    }
}

// ═══════════════════════════════════════════════════════════════════
//  Chunk reader — binary navigation over an SbFile
// ═══════════════════════════════════════════════════════════════════

/// Tracks one open chunk's position and expected size.
#[derive(Debug)]
struct ChunkInfo {
    /// File position immediately after reading the 12-byte header (tag+size+version).
    position_after_header: u64,
    /// Size field from the chunk header (includes version + payload).
    expected_size: u32,
    /// Validated exclusive end, contained in both the file and enclosing chunk.
    end: u64,
    /// Tag (for error messages).
    tag: [u8; 4],
}

/// Chunk-aware binary reader wrapping [`SbFile`].
///
/// Provides chunk-stack navigation: open/close nested chunks while
/// validating tag + size + version of each one.
pub struct ChunkReader {
    file: SbFile,
    chunk_stack: Vec<ChunkInfo>,
    record_names: std::collections::BTreeMap<String, Vec<String>>,
}

impl ChunkReader {
    pub fn new(file: SbFile) -> Self {
        Self {
            file,
            chunk_stack: Vec::new(),
            record_names: Default::default(),
        }
    }

    fn ensure_available(&mut self, count: u64, field: &str) -> Result<(), LevelError> {
        let offset = self.file.tell();
        let end = self
            .chunk_stack
            .last()
            .map_or_else(|| self.file.get_size(), |info| info.end);
        if offset > end || count > end - offset {
            return Err(LegacyReader::new(&mut self.file)
                .invalid_value(
                    offset,
                    field,
                    format_args!("{count} bytes at {offset}, boundary at {end}"),
                    "a read or skip contained in the current chunk and file",
                )
                .into());
        }
        Ok(())
    }

    fn validate_chunk_size(&mut self, size: u32) -> Result<(), LevelError> {
        if size < 4 {
            let offset = self.file.tell() - 4;
            return Err(LegacyReader::new(&mut self.file)
                .invalid_value(
                    offset,
                    "chunk size",
                    size,
                    "at least 4 bytes for the version",
                )
                .into());
        }
        Ok(())
    }

    /// Open a chunk: read and validate tag + size + version, push onto stack.
    pub fn chunk_start(
        &mut self,
        expected_tag: &[u8; 4],
        expected_version: u32,
    ) -> Result<(), LevelError> {
        self.chunk_start_versions(expected_tag, expected_version, &[])
            .map(|_| ())
    }

    fn chunk_start_versions(
        &mut self,
        expected_tag: &[u8; 4],
        expected_version: u32,
        additional_versions: &[u32],
    ) -> Result<u32, LevelError> {
        let mut tag = [0u8; 4];
        self.ensure_available(4, "chunk tag")?;
        LegacyReader::new(&mut self.file).read_bytes("chunk tag", &mut tag)?;

        self.ensure_available(4, "chunk size")?;
        let size = LegacyReader::new(&mut self.file).read_u32("chunk size")?;

        self.validate_chunk_size(size)?;
        self.ensure_available(4, "chunk version")?;
        let version = LegacyReader::new(&mut self.file).read_u32("chunk version")?;
        self.ensure_available(u64::from(size - 4), "chunk payload")?;

        if tag != *expected_tag {
            return Err(LevelError::ChunkTagMismatch {
                expected: tag_str(expected_tag),
                found: tag_str(&tag),
            });
        }

        if version != expected_version && !additional_versions.contains(&version) {
            return Err(LevelError::ChunkVersionMismatch {
                tag: tag_str(&tag),
                expected: expected_version,
                found: version,
            });
        }

        let pos = self.file.tell();
        self.chunk_stack.push(ChunkInfo {
            position_after_header: pos,
            expected_size: size,
            end: pos + u64::from(size - 4),
            tag,
        });

        Ok(version)
    }

    /// Spellforge adds a name before each record in selected full-game chunks.
    fn named_chunk_start(
        &mut self,
        format: LevelFormat,
        tag: &[u8; 4],
        base_version: u32,
    ) -> Result<bool, LevelError> {
        let additional = [base_version + 1];
        let versions = match format {
            LevelFormat::Fullgame => additional.as_slice(),
            LevelFormat::Demo => &[],
        };
        Ok(self.chunk_start_versions(tag, base_version, versions)? != base_version)
    }

    fn read_record_name(&mut self, named: bool, group: &str) -> Result<(), LevelError> {
        if named {
            let name = self.read_string()?;
            self.record_names
                .entry(group.to_owned())
                .or_default()
                .push(name);
        }
        Ok(())
    }

    /// Close the current chunk: validate consumed size, pop from stack.
    pub fn chunk_end(&mut self) -> Result<(), LevelError> {
        let info = self
            .chunk_stack
            .last()
            .expect("chunk_end called without matching chunk_start");

        let current_pos = self.file.tell();
        // Real size = bytes read since header + sizeof(version u32).
        let consumed = u32::try_from(current_pos - info.position_after_header + 4)
            .expect("reads are bounded by the validated u32 chunk size");

        if consumed != info.expected_size {
            return Err(LevelError::ChunkSizeMismatch {
                tag: tag_str(&info.tag),
                expected: info.expected_size,
                consumed,
            });
        }
        self.chunk_stack.pop();
        Ok(())
    }

    /// Peek at the next chunk's 4-byte tag without consuming it.
    pub fn peek_next_chunk(&mut self) -> Result<[u8; 4], LevelError> {
        let mut tag = [0u8; 4];
        self.ensure_available(4, "chunk tag")?;
        LegacyReader::new(&mut self.file).read_bytes("chunk tag", &mut tag)?;
        LegacyReader::new(&mut self.file).skip(-4, "rewind peeked tag")?;
        Ok(tag)
    }

    /// Skip over an entire chunk (tag + size + data).
    ///
    /// File pointer must be at the start of the tag (e.g. after `peek_next_chunk`).
    pub fn skip_chunk(&mut self) -> Result<(), LevelError> {
        self.ensure_available(4, "chunk tag")?;
        LegacyReader::new(&mut self.file).read_bytes("chunk tag", &mut [0; 4])?;
        self.ensure_available(4, "chunk size")?;
        let size = LegacyReader::new(&mut self.file).read_u32("chunk size")?;
        self.validate_chunk_size(size)?;
        self.ensure_available(u64::from(size), "skip chunk payload")?;
        LegacyReader::new(&mut self.file).skip(size as i64, "skip chunk payload")?;
        Ok(())
    }

    /// Returns true if we've consumed all data in the current (topmost) chunk.
    pub fn at_end_of_chunk(&mut self) -> bool {
        if let Some(info) = self.chunk_stack.last() {
            let current_pos = self.file.tell();
            current_pos == info.end
        } else {
            self.file.tell() >= self.file.get_size()
        }
    }

    /// Returns the number of bytes remaining in the current chunk payload.
    pub fn remaining_in_chunk(&mut self) -> usize {
        if let Some(info) = self.chunk_stack.last() {
            let current_pos = self.file.tell();
            (info.end - current_pos) as usize
        } else {
            0
        }
    }

    // ── Typed binary readers ───────────────────────────────────

    pub fn read_u8(&mut self) -> Result<u8, LevelError> {
        self.ensure_available(1, "chunk payload u8")?;
        Ok(LegacyReader::new(&mut self.file).read_u8("chunk payload u8")?)
    }

    pub fn read_i16(&mut self) -> Result<i16, LevelError> {
        self.ensure_available(2, "chunk payload i16")?;
        Ok(LegacyReader::new(&mut self.file).read_i16("chunk payload i16")?)
    }

    pub fn read_u16(&mut self) -> Result<u16, LevelError> {
        self.ensure_available(2, "chunk payload u16")?;
        Ok(LegacyReader::new(&mut self.file).read_u16("chunk payload u16")?)
    }

    pub fn read_u32(&mut self) -> Result<u32, LevelError> {
        self.ensure_available(4, "chunk payload u32")?;
        Ok(LegacyReader::new(&mut self.file).read_u32("chunk payload u32")?)
    }

    pub fn read_bool(&mut self) -> Result<bool, LevelError> {
        self.ensure_available(1, "chunk payload bool")?;
        Ok(LegacyReader::new(&mut self.file).read_bool("chunk payload bool")?)
    }

    pub fn read_i32(&mut self) -> Result<i32, LevelError> {
        self.ensure_available(4, "chunk payload i32")?;
        Ok(LegacyReader::new(&mut self.file).read_i32("chunk payload i32")?)
    }

    pub fn read_f32(&mut self) -> Result<f32, LevelError> {
        self.ensure_available(4, "chunk payload f32")?;
        Ok(LegacyReader::new(&mut self.file).read_f32("chunk payload f32")?)
    }

    pub fn read_string(&mut self) -> Result<String, LevelError> {
        // Validate the declared byte length against this chunk before allocating;
        // the general legacy string reader only knows the underlying file.
        self.ensure_available(2, "chunk payload string.length")?;
        let length = LegacyReader::new(&mut self.file).read_u16("chunk payload string.length")?;
        self.ensure_available(u64::from(length), "chunk payload string.bytes")?;
        let mut bytes = vec![0; usize::from(length)];
        LegacyReader::new(&mut self.file).read_bytes("chunk payload string.bytes", &mut bytes)?;
        Ok(String::from_utf8_lossy(&bytes).into_owned())
    }

    pub fn read_bytes(&mut self, count: usize) -> Result<Vec<u8>, LevelError> {
        self.ensure_available(count as u64, "chunk payload bytes")?;
        let mut buf = vec![0u8; count];
        LegacyReader::new(&mut self.file).read_bytes("chunk payload bytes", &mut buf)?;
        Ok(buf)
    }

    /// Read a padding byte (fullgame format only). No-op for demo format.
    pub fn read_padding_if_fullgame(&mut self, format: LevelFormat) -> Result<(), LevelError> {
        if format.is_fullgame() {
            let _dummy = self.read_u8()?;
        }
        Ok(())
    }
}

/// Convert a 4-byte tag to a printable string.
fn tag_str(tag: &[u8; 4]) -> String {
    String::from_utf8_lossy(tag).into_owned()
}

// ═══════════════════════════════════════════════════════════════════
//  Parsed data structures
// ═══════════════════════════════════════════════════════════════════

/// Mission header from the HEAD/FOOT chunk.
#[derive(
    Debug,
    Clone,
    Serialize,
    Deserialize,
    robin_state_hash_derive::StateHash,
    bitcode::Encode,
    bitcode::Decode,
)]
pub struct MissionHeader {
    pub control_crc: u32,
    pub ambiance: u32,
    pub map_filename: String,
    pub mission_profile_id: u32,
}

/// Beam-me spawn point from the GOOD/SCOT chunk.
#[derive(
    Debug,
    Clone,
    Serialize,
    Deserialize,
    robin_state_hash_derive::StateHash,
    bitcode::Encode,
    bitcode::Decode,
)]
pub struct BeamMe {
    pub position: MapPoint,
    pub direction: u32,
    pub action: u32,
    pub projection_area: u16,
    pub sector: u16,
    pub layer: u16,
    pub material: u32,
    pub action_required: BeamMeActions,
    pub index: u16,
    pub script: Option<String>,
    pub required_pc: u8,
    /// Optional Rust-port override used by legacy-mission roster mods while
    /// preserving the authored beam-me and script-table slot.
    #[serde(default)]
    pub profile_override: Option<u32>,
    /// Preserve Robin-only mission behavior for a visually replaced PC.
    #[serde(default)]
    pub robin_role: bool,
}

/// Action requirement flags for beam-me spawn points.
#[derive(
    Debug,
    Clone,
    Default,
    Serialize,
    Deserialize,
    robin_state_hash_derive::StateHash,
    bitcode::Encode,
    bitcode::Decode,
)]
pub struct BeamMeActions {
    pub climb: bool,
    pub jump: bool,
    pub lockpick: bool,
    pub archery: bool,
    pub carry: bool,
    pub tie: bool,
    pub stun: bool,
    pub lever: bool,
    pub eat: bool,
    pub search: bool,
}

/// Raw soldier data from the EVIL/BORG sub-chunk.
///
/// Original AI initializes both patrol identifiers to `0xFFFF`; zero is a
/// valid hiking-path index and must never be used to mean "no patrol".
pub const NO_HIKING_PATH_ID: u16 = u16::MAX;

#[derive(
    Debug,
    Clone,
    Serialize,
    Deserialize,
    robin_state_hash_derive::StateHash,
    bitcode::Encode,
    bitcode::Decode,
)]
pub struct RawSoldier {
    pub position_x: u16,
    pub position_y: u16,
    pub direction: u32,
    pub action: u32,
    pub obstacle_index: u16,
    pub sector: u16,
    pub layer: u16,
    pub material: u32,
    pub profile_number: u32,
    /// Readable hackable-level identifier; legacy missions use the numeric
    /// profile number above.
    #[serde(default)]
    pub profile_id: Option<String>,
    /// Optional Rust-port extension. Legacy RHM files leave this unset and
    /// derive allegiance from `SoldierProfile::hostile` as before.
    #[serde(default)]
    pub allegiance: Option<u16>,
    /// Optional player command surface, independent from allegiance.
    #[serde(default)]
    pub command_interface: CommandInterface,
    /// Mission bookkeeping role, independent from body type and allegiance.
    #[serde(default)]
    pub mission_role: MissionRole,
    /// Default combat engagement policy.
    #[serde(default)]
    pub combat_stance: CombatStance,
    /// Custom missions may bypass the normal town-map fog silhouette.
    #[serde(default)]
    pub revealed: bool,
    pub tower_guard: bool,
    pub company_number: u32,
    pub drunk_level: u32,
    pub money: u32,
    pub subordinate_ids: Vec<u16>,
    pub path_id: u16,
    pub alert_path_id: u16,
    /// Script class name (if the soldier is script-bound).
    pub script_class: Option<String>,
}

impl RawSoldier {
    /// Resolve the same profile for spawning and preloading dependencies.
    /// Named mod references take precedence over the legacy numeric slot.
    pub fn profile_index(
        &self,
        profiles: &crate::profiles::ProfileManager,
    ) -> Result<crate::profiles::SoldierProfileIdx, String> {
        let index = match self.profile_id.as_deref() {
            Some(identifier) => profiles.soldier_idx_by_identifier(identifier)?,
            None => crate::profiles::SoldierProfileIdx(self.profile_number),
        };
        profiles
            .get_soldier(index)
            .ok_or_else(|| format!("mission soldier references missing profile {index}"))?;
        Ok(index)
    }
}

/// Raw civilian data from the CIVI/OILE sub-chunk.
#[derive(
    Debug,
    Clone,
    Serialize,
    Deserialize,
    robin_state_hash_derive::StateHash,
    bitcode::Encode,
    bitcode::Decode,
)]
pub struct RawCivilian {
    pub position_x: u16,
    pub position_y: u16,
    pub direction: u32,
    pub action: u32,
    pub obstacle_index: u16,
    pub sector: u16,
    pub layer: u16,
    pub material: u32,
    pub profile_number: u32,
    /// Optional Rust-port extension. Legacy RHM files leave this unset and
    /// derive allegiance from the civilian profile attitude as before.
    #[serde(default)]
    pub allegiance: Option<u16>,
    pub path_id: u16,
    pub money: u32,
    /// Scroll sets for beggars (10 sets, each a list of scroll IDs).
    /// `None` for non-beggar civilians.
    pub beggar_scroll_sets: Option<Vec<Vec<u16>>>,
    /// Script class name (if the civilian is script-bound).
    pub script_class: Option<String>,
}

/// Raw target data from the TGET/BOOM sub-chunk.
#[derive(
    Debug,
    Clone,
    Serialize,
    Deserialize,
    robin_state_hash_derive::StateHash,
    bitcode::Encode,
    bitcode::Decode,
)]
pub struct RawTarget {
    pub position_x: i16,
    pub position_y: i16,
    pub position_z: i16,
    pub direction: u32,
    pub action: u32,
    pub obstacle_index: u16,
    pub sector: u16,
    pub layer: u16,
    pub filename: String,
    pub profile_name: String,
    pub action_filter: u32,
    pub action_position_x: i16,
    pub action_position_y: i16,
    pub action_sector: u16,
    pub action_layer: u16,
    pub polyline: Vec<(i16, i16)>,
    pub blit_type: u8,
    pub script_class: Option<String>,
    /// Rust-port extension for roster mods whose interactive stand-in target
    /// should render a real character sprite (for example a tied prisoner).
    #[serde(default)]
    pub character_sprite: bool,
}

/// Raw bonus data from the BONU/ZORG chunk.
#[derive(
    Debug,
    Clone,
    Serialize,
    Deserialize,
    robin_state_hash_derive::StateHash,
    bitcode::Encode,
    bitcode::Decode,
)]
pub struct RawBonus {
    pub bonus_type: u16,
    pub quantity: u16,
    pub position_x: u16,
    pub position_y: u16,
    pub direction: u32,
    pub action: u32,
    pub obstacle_index: u16,
    pub sector: u16,
    pub layer: u16,
}

/// Raw PC-to-rescue data from the PRIS/TOTO sub-chunk.
#[derive(
    Debug,
    Clone,
    Serialize,
    Deserialize,
    robin_state_hash_derive::StateHash,
    bitcode::Encode,
    bitcode::Decode,
)]
pub struct RawPcRescue {
    pub position_x: i16,
    pub position_y: i16,
    pub direction: u32,
    pub action: u32,
    pub obstacle_index: u16,
    pub sector: u16,
    pub layer: u16,
    pub material: u32,
    pub profile_index: u32,
    /// Optional Rust-port extension for custom multi-team missions.
    #[serde(default)]
    pub allegiance: Option<u16>,
    /// Who owns moment-to-moment decisions for this hero.
    #[serde(default = "default_scripted_decision_policy")]
    pub decision_policy: DecisionPolicy,
    /// Player-facing command surface, if any.
    #[serde(default)]
    pub command_interface: CommandInterface,
    /// Mission bookkeeping role.
    #[serde(default = "default_rescue_mission_role")]
    pub mission_role: MissionRole,
    /// Combat engagement policy.
    #[serde(default)]
    pub combat_stance: CombatStance,
    /// Readable soldier-profile identifier supplying the established enemy
    /// AI's personality/decision parameters for an AI-controlled hero.
    #[serde(default)]
    pub ai_profile: Option<String>,
    /// Makes a custom-mission PC immediately player-controllable instead of
    /// treating it as a normal rescue target.
    #[serde(default)]
    pub playable: bool,
    pub attributes: u32,
    pub script_class: Option<String>,
}

/// Raw scroll data from the PARC/SKRO chunk.
#[derive(
    Debug,
    Clone,
    Serialize,
    Deserialize,
    robin_state_hash_derive::StateHash,
    bitcode::Encode,
    bitcode::Decode,
)]
pub struct RawScroll {
    pub position_x: u16,
    pub position_y: u16,
    pub direction: u32,
    pub action: u32,
    pub obstacle_index: u16,
    pub sector: u16,
    pub layer: u16,
    /// Presence per difficulty level (Easy/Medium/Hard).
    pub presence: [bool; 3],
    pub tutorial: bool,
    pub force_visible: bool,
    pub script_class: Option<String>,
}

// ═══════════════════════════════════════════════════════════════════
//  Tactic (AI) data structures
// ═══════════════════════════════════════════════════════════════════

/// Reinforcement door spawn point from the REIN/POW sub-chunk.
#[derive(
    Debug,
    Clone,
    Serialize,
    Deserialize,
    robin_state_hash_derive::StateHash,
    bitcode::Encode,
    bitcode::Decode,
)]
pub struct RawReinforcementPoint {
    pub x: i16,
    pub y: i16,
    pub direction: u32,
    pub action: u32,
    pub obstacle_index: u16,
    pub sector: u16,
    pub layer: u16,
}

/// Ambush trigger point from the AMBU/BUSH sub-chunk.
#[derive(
    Debug,
    Clone,
    Serialize,
    Deserialize,
    robin_state_hash_derive::StateHash,
    bitcode::Encode,
    bitcode::Decode,
)]
pub struct RawAmbushPoint {
    pub x: i16,
    pub y: i16,
    pub sector: u16,
    pub level: u16,
}

/// Seek/search point from the SEAR/HOLE sub-chunk.
#[derive(
    Debug,
    Clone,
    Serialize,
    Deserialize,
    robin_state_hash_derive::StateHash,
    bitcode::Encode,
    bitcode::Decode,
)]
pub struct RawSeekPoint {
    pub x: i16,
    pub y: i16,
    pub sector: u16,
    pub level: u16,
    pub direction: u16,
}

/// Archery point within an archery sector, from the ARCH/NLIP sub-chunk.
#[derive(
    Debug,
    Clone,
    Serialize,
    Deserialize,
    robin_state_hash_derive::StateHash,
    bitcode::Encode,
    bitcode::Decode,
)]
pub struct RawArcheryPoint {
    pub x: u16,
    pub y: u16,
    pub sector: u16,
    pub is_shooting_point: bool,
    pub direction: u16,
}

/// Archery sector (a path with shooting positions) from the ARCH/NLIP sub-chunk.
#[derive(
    Debug,
    Clone,
    Serialize,
    Deserialize,
    robin_state_hash_derive::StateHash,
    bitcode::Encode,
    bitcode::Decode,
)]
pub struct RawArcherySector {
    pub sector_ref: u16,
    pub polygon: SectorPolygon,
    pub points: Vec<RawArcheryPoint>,
}

/// All tactic data from the TACTIC (AI /HIRN) chunk.
#[derive(
    Debug,
    Clone,
    Serialize,
    Deserialize,
    robin_state_hash_derive::StateHash,
    bitcode::Encode,
    bitcode::Decode,
)]
pub struct RawTacticData {
    pub reinforcement_points: Vec<RawReinforcementPoint>,
    pub ambush_points: Vec<RawAmbushPoint>,
    pub seek_points: Vec<RawSeekPoint>,
    pub archery_sectors: Vec<RawArcherySector>,
}

// ═══════════════════════════════════════════════════════════════════
//  Proto-level data structures
// ═══════════════════════════════════════════════════════════════════

/// A polygon read from a sector — just a list of 2D points (the sector
/// boundary).
#[derive(
    Debug,
    Clone,
    Default,
    Serialize,
    Deserialize,
    robin_state_hash_derive::StateHash,
    bitcode::Encode,
    bitcode::Decode,
)]
pub struct SectorPolygon {
    pub points: Vec<(i16, i16)>,
}

/// A motion obstacle within a motion area.
#[derive(
    Debug,
    Clone,
    Serialize,
    Deserialize,
    robin_state_hash_derive::StateHash,
    bitcode::Encode,
    bitcode::Decode,
)]
pub struct RawMotionObstacle {
    pub state_id: u32,
    pub polygon: SectorPolygon,
    /// Exact projected contour for physical landing collision. Its rounded
    /// footprint must equal the integer polygon; obstacle identity stays shared.
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub precise_polygon: Vec<[f64; 2]>,
}

impl RawMotionObstacle {
    pub fn validate_precise_polygon(&self) -> Result<(), String> {
        validate_precise_motion_polygon(&self.polygon, &self.precise_polygon)
    }
}

fn validate_precise_motion_polygon(
    grid_polygon: &SectorPolygon,
    precise_polygon: &[[f64; 2]],
) -> Result<(), String> {
    use geo::{Area, BooleanOps, Validation};
    if precise_polygon.is_empty() {
        return Ok(());
    }
    if precise_polygon.len() < 3
        || precise_polygon.iter().flatten().any(|v| {
            !v.is_finite() || *v < f64::from(i16::MIN) - 0.5 || *v >= f64::from(i16::MAX) + 0.5
        })
    {
        return Err(
            "precise motion obstacle needs a finite contour within the movement grid".into(),
        );
    }
    let polygon = |points: Vec<(f64, f64)>| geo::Polygon::new(points.into(), vec![]);
    let exact = polygon(precise_polygon.iter().map(|&[x, y]| (x, y)).collect());
    let mut grid_points = precise_polygon
        .iter()
        .map(|&[x, y]| ((x + 0.5).floor(), (y + 0.5).floor()))
        .collect::<Vec<_>>();
    // Grid rounding can collapse a narrow corner into a zero-width spike.
    // Remove only exactly collinear grid vertices, as the compiler does.
    loop {
        if grid_points.len() < 3 {
            return Err("precise motion obstacle collapses on the grid".into());
        }
        let redundant = (0..grid_points.len()).find(|&i| {
            let a = grid_points[(i + grid_points.len() - 1) % grid_points.len()];
            let b = grid_points[i];
            let c = grid_points[(i + 1) % grid_points.len()];
            (b.0 - a.0) * (c.1 - b.1) == (b.1 - a.1) * (c.0 - b.0)
        });
        let redundant = redundant.or_else(|| {
            if grid_points.len() < 4 {
                return None;
            }
            let cross = |a: (f64, f64), b: (f64, f64), c: (f64, f64)| {
                (b.0 - a.0) * (c.1 - a.1) - (b.1 - a.1) * (c.0 - a.0)
            };
            let removable = |p: (f64, f64), a: (f64, f64), b: (f64, f64)| {
                let length = (b.0 - a.0).powi(2) + (b.1 - a.1).powi(2);
                length > 0. && cross(a, b, p).powi(2) <= length / 2.
            };
            // Match the compiler's repair of a crossed corner narrower than
            // grid-rounding error. The validated precise contour stays intact.
            for i in 0..grid_points.len() {
                let a = grid_points[i];
                let b = grid_points[(i + 1) % grid_points.len()];
                let c = grid_points[(i + 2) % grid_points.len()];
                let d = grid_points[(i + 3) % grid_points.len()];
                if cross(a, b, c) * cross(a, b, d) >= 0. || cross(c, d, a) * cross(c, d, b) >= 0. {
                    continue;
                }
                if removable(b, a, c) {
                    return Some((i + 1) % grid_points.len());
                }
                if removable(c, b, d) {
                    return Some((i + 2) % grid_points.len());
                }
            }
            None
        });
        let Some(index) = redundant else {
            break;
        };
        grid_points.remove(index);
    }
    let rounded = polygon(grid_points);
    let raw = polygon(
        grid_polygon
            .points
            .iter()
            .map(|&(x, y)| (f64::from(x), f64::from(y)))
            .collect(),
    );
    exact
        .check_validation()
        .map_err(|error| format!("invalid precise motion obstacle: {error:?}"))?;
    rounded
        .check_validation()
        .map_err(|error| format!("invalid rounded precise motion obstacle: {error:?}"))?;
    raw.check_validation()
        .map_err(|error| format!("invalid motion obstacle: {error:?}"))?;
    if exact.unsigned_area() == 0.0 || rounded.xor(&raw).unsigned_area() != 0.0 {
        return Err("precise motion obstacle does not match its grid contour".into());
    }
    Ok(())
}

/// A motion area (walkable polygon + skeleton + obstacles).
#[derive(
    Debug,
    Clone,
    Serialize,
    Deserialize,
    robin_state_hash_derive::StateHash,
    bitcode::Encode,
    bitcode::Decode,
)]
pub struct RawMotionArea {
    pub is_lift: bool,
    pub state_id: u32,
    pub polygon: SectorPolygon,
    /// Pre-grid walking boundary, used for physical landing support. Rounding
    /// must reproduce the same navigation polygon.
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub precise_polygon: Vec<[f64; 2]>,
    /// Skeleton segments for fast line-of-sight checks.
    pub skeleton_segments: Vec<((i16, i16), (i16, i16))>,
    pub flags: u32,
    pub obstacles: Vec<RawMotionObstacle>,
}

/// Motion data loaded from the MOTION chunk.
/// Contains the raw motion obstacle geometry and the pathfinder graph bytes.
#[derive(
    Debug,
    Clone,
    Serialize,
    Deserialize,
    robin_state_hash_derive::StateHash,
    bitcode::Encode,
    bitcode::Decode,
)]
pub struct RawMotionData {
    /// Retain binary-level shortcut rounding and elevation-line ownership.
    /// Authored geometry uses exact corridor checks and receiver recovery.
    #[serde(default)]
    pub legacy_navigation: bool,
    /// Motion areas per layer: `layers[layer][area]`.
    pub layers: Vec<Vec<RawMotionArea>>,
    /// Raw bytes of the pathfinder graph (parsed later by `PathGraph::load_from_proto_stream`).
    pub graph_bytes: Vec<u8>,
}

/// Sprite identification for an animation-kind frame entry.
///
/// Stores just the names needed to look up the sprite — the actual frame
/// data is loaded later via the sprite scriptor.
#[derive(
    Debug,
    Clone,
    Serialize,
    Deserialize,
    robin_state_hash_derive::StateHash,
    bitcode::Encode,
    bitcode::Decode,
)]
pub struct RawSpriteRef {
    /// Sprite resource basename (e.g. "trap01"); resolution adds the RHS extension.
    pub frame_profile_name: String,
    /// Profile name within the file.
    pub profile_name: String,
    /// Position X.
    pub position_x: i16,
    /// Position Y.
    pub position_y: i16,
    /// Elevation (Z height).
    pub elevation: u16,
}

/// Data for a single FX element loaded from the proto-level stream.
#[derive(
    Debug,
    Clone,
    Serialize,
    Deserialize,
    robin_state_hash_derive::StateHash,
    bitcode::Encode,
    bitcode::Decode,
)]
pub struct RawElementFx {
    pub sprite: RawSpriteRef,
    /// Shadow/rendering mode: 0 = blocky, non-zero = needs shadow.
    pub blit_type: u8,
    pub active: bool,
    pub force_display: bool,
    /// Display masking polyline (screen-space).
    pub display_polyline: Vec<(i16, i16)>,
}

/// Reference to a mask in the grid by layer + index.
#[derive(
    Debug,
    Clone,
    Copy,
    Serialize,
    Deserialize,
    robin_state_hash_derive::StateHash,
    bitcode::Encode,
    bitcode::Decode,
)]
pub struct MaskRef {
    pub layer: u16,
    pub index: u16,
}

/// A single patch (interactive terrain area) loaded from the proto-level.
#[derive(
    Debug,
    Clone,
    Serialize,
    Deserialize,
    robin_state_hash_derive::StateHash,
    bitcode::Encode,
    bitcode::Decode,
)]
pub struct RawPatch {
    pub element_fx: RawElementFx,
    pub active: bool,
    /// Pathfinder changing obstacles value (0 = none).
    /// If non-zero, raw value is `(original - 1) >> 1`.
    pub pathfinder_changing_obstacles: u32,
    pub pathfinder_sector: Option<u16>,
    pub pathfinder_layer: Option<u16>,
    /// Extra navigation areas affected by one assembled asset transition.
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub additional_motion_changes: Vec<PatchMotionChange>,
    pub start_animation_valid: bool,
    pub transition_animation_valid: bool,
    pub end_animation_valid: bool,
    pub waypoint: (i16, i16),
    pub sector: u16,
    pub layer: u16,
    /// Definitive flag (inverted during load: `!value`).
    pub definitive: bool,
    pub integrate_in_background: bool,
    /// Old state mask references (layer + index pairs).
    pub old_masks: Vec<MaskRef>,
    /// Old state sight obstacle indices.
    pub old_sight_obstacles: Vec<u16>,
    /// Old clickable sector polygon.
    pub old_mouse_sector: SectorPolygon,
    /// Old masking mouse sector polygon.
    pub old_masking_sector: SectorPolygon,
    /// New state mask references.
    pub new_masks: Vec<MaskRef>,
    /// New state sight obstacle indices.
    pub new_sight_obstacles: Vec<u16>,
    /// New clickable sector polygon.
    pub new_mouse_sector: SectorPolygon,
    /// New masking mouse sector polygon.
    pub new_masking_sector: SectorPolygon,
    /// Apply sector polygon (trigger zone).
    pub apply_sector: SectorPolygon,
    /// No-apply sector polygon.
    pub no_apply_sector: SectorPolygon,
    pub door_triggered: bool,
    pub triggers_door: bool,
    /// Door indices (into the gates array).
    pub door_indices: Vec<u16>,
    /// Final layer value (read at end of patch).
    pub final_layer: u16,
}

#[derive(
    Debug,
    Clone,
    Copy,
    Serialize,
    Deserialize,
    robin_state_hash_derive::StateHash,
    bitcode::Encode,
    bitcode::Decode,
)]
pub struct PatchMotionChange {
    pub layer: u16,
    pub sector: u16,
    /// Index of the complementary initial/applied bit pair in the area's state word.
    pub changing_obstacle: u16,
}

/// CHUNK_MISC data.
#[derive(
    Debug,
    Clone,
    Serialize,
    Deserialize,
    robin_state_hash_derive::StateHash,
    bitcode::Encode,
    bitcode::Decode,
)]
pub struct ProtoMisc {
    pub control_crc: u32,
    pub forest_level: bool,
    pub default_material: u32,
}

// ── Proto-level chunk structs ────────────────────────────────────

/// Material sector from the MAT/TEXT chunk.
#[derive(
    Debug,
    Clone,
    Serialize,
    Deserialize,
    robin_state_hash_derive::StateHash,
    bitcode::Encode,
    bitcode::Decode,
)]
pub struct RawMaterialSector {
    pub material: u8,
    pub polygon: SectorPolygon,
}

/// Light/shadow sector from the LZ/DARK chunk.
#[derive(
    Debug,
    Clone,
    Serialize,
    Deserialize,
    robin_state_hash_derive::StateHash,
    bitcode::Encode,
    bitcode::Decode,
)]
pub struct RawLightSector {
    pub layer: u16,
    pub polygon: SectorPolygon,
    pub ambience: u32,
}

/// Elevation line from the BOND/007 chunk.
#[derive(
    Debug,
    Clone,
    Serialize,
    Deserialize,
    robin_state_hash_derive::StateHash,
    bitcode::Encode,
    bitcode::Decode,
)]
pub struct RawElevationLine {
    pub point_a: (i16, i16),
    pub point_b: (i16, i16),
    /// Generated receiving seams may lie between integer map coordinates.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub precise_points: Option<[[f32; 2]; 2]>,
    pub right_obstacle_index: u16,
    pub left_obstacle_index: u16,
    pub layer: u16,
}

impl RawElevationLine {
    pub fn map_endpoints(&self) -> [[f32; 2]; 2] {
        self.precise_points.unwrap_or([
            [f32::from(self.point_a.0), f32::from(self.point_a.1)],
            [f32::from(self.point_b.0), f32::from(self.point_b.1)],
        ])
    }
}

/// Mask type bitmask constants.
pub const MASK_CHARACTER: u8 = 1;
pub const MASK_PROJECTILE: u8 = 2;
pub const MASK_VIEW: u8 = 4;
pub const MASK_OBSTACLE: u8 = 16;

/// Mask data from the MASK/FACE chunk.
#[derive(
    Debug,
    Clone,
    Serialize,
    Deserialize,
    robin_state_hash_derive::StateHash,
    bitcode::Encode,
    bitcode::Decode,
)]
pub struct RawMask {
    pub layer: u16,
    pub mask_type: u8,
    /// Character masking polyline (present when `mask_type & MASK_CHARACTER`).
    pub character_polyline: Option<Vec<(i16, i16)>>,
    /// Projectile masking polyline (present when `mask_type & MASK_PROJECTILE`).
    pub projectile_polyline: Option<Vec<(i16, i16)>>,
    /// Bounding box top-left corner.
    pub box_top_left: (i16, i16),
    /// Bounding box size (width, height).
    pub box_size: (i16, i16),
    /// Raw mask bitmap data.
    pub mask_data: Vec<u8>,
    /// Obstacle indices (present when `mask_type & MASK_OBSTACLE`).
    pub obstacle_indices: Vec<u16>,
}

/// 3D obstacle point used by sight obstacles.
#[derive(
    Debug,
    Clone,
    Serialize,
    Deserialize,
    robin_state_hash_derive::StateHash,
    bitcode::Encode,
    bitcode::Decode,
)]
pub struct RawObstaclePoint {
    pub x: f32,
    pub y: f32,
    pub z_bottom: f32,
    pub z_top: f32,
}

/// Sight obstacle from the SGHT/WOAW chunk.
#[derive(
    Debug,
    Clone,
    Serialize,
    Deserialize,
    robin_state_hash_derive::StateHash,
    bitcode::Encode,
    bitcode::Decode,
)]
pub struct RawSightObstacle {
    /// Initial physical activity; receiving planes and materials remain available.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub initial_active: Option<bool>,
    pub points: Vec<RawObstaclePoint>,
    /// Ordered world-space plane anchors for a thin receiving surface. Polygon
    /// clipping must not change the anchors used for float32 height evaluation.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub projection_plane: Option<[[f32; 3]; 3]>,
    /// Projection area (sector, layer) if this is a projection area.
    pub projection_area: Option<(u16, u16)>,
    pub opaque: bool,
    pub solid: bool,
    pub mouse: bool,
    pub show_shadow_polygon: bool,
    pub default_material: u8,
    pub material_indices: Vec<u16>,
}

/// Sound source kind constant: KIND_SINGLE=0, KIND_LOOPED=1,
/// KIND_DELAYED=2, KIND_VOLATILE=3.
const SOUND_KIND_DELAYED: u8 = 2;

/// Sound source from the SND/LOUD chunk.
#[derive(
    Debug,
    Clone,
    Serialize,
    Deserialize,
    robin_state_hash_derive::StateHash,
    bitcode::Encode,
    bitcode::Decode,
)]
pub struct RawSoundSource {
    pub id: i32,
    pub active: bool,
    pub source_kind: u8,
    /// Delay parameters (min, max, stepping) when `source_kind == SOUND_KIND_DELAYED`.
    pub delayed_params: Option<(u16, u16, u16)>,
    pub global: bool,
    pub inner_distance: Option<u16>,
    pub outer_distance: Option<u16>,
    pub polyline: Option<Vec<(i16, i16)>>,
    /// Point indices beginning disconnected fragments of one emitter.
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub polyline_breaks: Vec<u32>,
    pub inner_volume: Option<u16>,
    pub outer_volume: Option<u16>,
    pub noise_covering_distance: Option<u16>,
    pub altitude: u8,
    pub ambience_filter: u32,
}

/// Jump zone from the JZ/PPPP chunk.
#[derive(
    Debug,
    Clone,
    Serialize,
    Deserialize,
    robin_state_hash_derive::StateHash,
    bitcode::Encode,
    bitcode::Decode,
)]
pub struct RawJumpZone {
    pub polygon: SectorPolygon,
    pub sector: u16,
    pub layer: u16,
    pub helper_needed: bool,
}

/// 3D jump line from the JZ/PPPP chunk.
#[derive(
    Debug,
    Clone,
    Serialize,
    Deserialize,
    robin_state_hash_derive::StateHash,
    bitcode::Encode,
    bitcode::Decode,
)]
pub struct RawJumpLine {
    pub point_a: (i16, i16, i16),
    pub point_b: (i16, i16, i16),
    pub jump_zone_index: u16,
}

/// Jump line pair from the JZ/PPPP chunk.
#[derive(
    Debug,
    Clone,
    Serialize,
    Deserialize,
    robin_state_hash_derive::StateHash,
    bitcode::Encode,
    bitcode::Decode,
)]
pub struct RawJumpLinePair {
    pub line1: RawJumpLine,
    pub line2: RawJumpLine,
    pub jump_long: bool,
}

/// Door data (shared between BUILDING and LIFT chunks).
#[derive(
    Debug,
    Clone,
    Serialize,
    Deserialize,
    robin_state_hash_derive::StateHash,
    bitcode::Encode,
    bitcode::Decode,
)]
pub struct RawDoor {
    /// The map compiler supplied the final inside approach; loading must not offset it.
    #[serde(default, skip_serializing_if = "std::ops::Not::not")]
    pub approach_prepared: bool,
    /// Export-prepared obstacle-state requirements for the animated passage.
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub passage_states: Vec<PassageStateRequirement>,
    /// Precise placed endpoints for compiled passages. Integer waypoints remain
    /// the spatial-index identity, not a source for recovering world positions.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub world_endpoints: Option<crate::physical_stair::PhysicalStairDoor>,
    pub door_type: u8,
    pub active: bool,
    pub locked_pc: bool,
    pub unlockable: bool,
    pub locked_npc_villain: bool,
    pub locked_npc_civilian: bool,
    pub locked_pc_after_patch: bool,
    pub unlockable_after_patch: bool,
    pub locked_npc_villain_after_patch: bool,
    pub locked_npc_civilian_after_patch: bool,
    pub door_sector: SectorPolygon,
    pub point_out: (i16, i16),
    pub sector_out: u16,
    pub layer_out: u16,
    pub point_mid: (i16, i16),
    pub point_in: (i16, i16),
    pub sector_in: u16,
    pub layer_in: u16,
}

#[derive(
    Debug,
    Clone,
    Serialize,
    Deserialize,
    robin_state_hash_derive::StateHash,
    bitcode::Encode,
    bitcode::Decode,
)]
#[serde(deny_unknown_fields)]
pub struct PassageStateRequirement {
    pub layer: u16,
    pub area: u16,
    /// At least one mask must match; no masks means permanently blocked.
    pub allowed_states: Vec<u32>,
}

/// Place an inside approach at the animation's fixed offset from its midpoint.
/// Shared by runtime door loading and compiled receiving-boundary construction.
pub fn offset_door_approach(inside: [f32; 2], middle: [f32; 2], distance: f32) -> [f32; 2] {
    let dx = inside[0] - middle[0];
    let dy = inside[1] - middle[1];
    let length = (dx * dx + dy * dy).sqrt();
    if length <= f32::EPSILON {
        return inside;
    }
    let scale = distance / length;
    [middle[0] + dx * scale, middle[1] + dy * scale]
}

/// Lift data from the LIFT/AZ chunk.
#[derive(
    Debug,
    Clone,
    Serialize,
    Deserialize,
    robin_state_hash_derive::StateHash,
    bitcode::Encode,
    bitcode::Decode,
)]
pub struct RawLift {
    /// Index of the associated motion area.
    pub motion_area_index: u16,
    pub lift_type: u8,
    pub doors: Vec<RawDoor>,
    pub direction: i16,
    /// Low/high door identities derived from placed landing heights. Binary
    /// levels leave this unset and retain spatial endpoint selection.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub endpoint_doors: Option<[u16; 2]>,
    /// Optional placed physical geometry for projection-independent traversal.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub physical_navigation: Option<crate::physical_stair::PhysicalStairNavigation>,
}

/// Building entry from the BUIL/FARM chunk.
#[derive(
    Debug,
    Clone,
    Serialize,
    Deserialize,
    robin_state_hash_derive::StateHash,
    bitcode::Encode,
    bitcode::Decode,
)]
pub enum RawBuildingEntry {
    /// A full building sector with doors.
    Building { doors: Vec<RawDoor> },
    /// Standalone doors (not part of a building).
    StandaloneDoors { doors: Vec<RawDoor> },
}

// ── Mission-only chunk structs ───────────────────────────────────

/// Script point from the SCRP/GULP chunk.
#[derive(
    Debug,
    Clone,
    Serialize,
    Deserialize,
    robin_state_hash_derive::StateHash,
    bitcode::Encode,
    bitcode::Decode,
)]
pub struct RawScriptPoint {
    pub x: i16,
    pub y: i16,
    pub sector: u16,
    pub layer: u16,
}

/// Script sector from the SCRP/GULP chunk.
#[derive(
    Debug,
    Clone,
    Serialize,
    Deserialize,
    robin_state_hash_derive::StateHash,
    bitcode::Encode,
    bitcode::Decode,
)]
pub struct RawScriptSector {
    pub polygon: SectorPolygon,
    pub sector_ref: u16,
    pub layer: u16,
    pub script_class: Option<String>,
}

/// Script line from the SCRP/GULP chunk.
///
/// No shipped mission stream emits a script line. The field is
/// kept here so that `RawScriptObjects` preserves the
/// `[points][lines][sectors]` layout literally, and so
/// `script_location_count` cannot off-by-N if a future SCRIPT-chunk version
/// reintroduces lines.
#[derive(
    Debug,
    Clone,
    Serialize,
    Deserialize,
    robin_state_hash_derive::StateHash,
    bitcode::Encode,
    bitcode::Decode,
)]
pub struct RawScriptLine {
    pub x1: i16,
    pub y1: i16,
    pub x2: i16,
    pub y2: i16,
    pub sector: u16,
    pub layer: u16,
}

/// Script objects loaded from the SCRP/GULP chunk.
/// Contains script points, lines, and sectors, indexed by the script system
/// via `GetLocationScript(id)` where id indexes the combined array in the
/// declared field order — `[points][lines][sectors]`.  `lines` is always
/// empty on shipped missions (see `RawScriptLine`).
#[derive(
    Debug,
    Clone,
    Serialize,
    Deserialize,
    robin_state_hash_derive::StateHash,
    bitcode::Encode,
    bitcode::Decode,
)]
pub struct RawScriptObjects {
    pub points: Vec<RawScriptPoint>,
    pub lines: Vec<RawScriptLine>,
    pub sectors: Vec<RawScriptSector>,
}

/// Building tenant data from the GUYS/CAVE chunk.
#[derive(
    Debug,
    Clone,
    Serialize,
    Deserialize,
    robin_state_hash_derive::StateHash,
    bitcode::Encode,
    bitcode::Decode,
)]
pub struct RawBuildingTenants {
    pub tenant_element_indices: Vec<u16>,
    pub arrow_reserve: bool,
}

// ── Hiking path data (PATH/PWAY/RAIL chunk) ───────────────────

/// Command attached to a waypoint — either a script class name or raw macro data.
#[derive(
    Debug,
    Clone,
    Serialize,
    Deserialize,
    robin_state_hash_derive::StateHash,
    bitcode::Encode,
    bitcode::Decode,
)]
pub enum WaypointCommand {
    None,
    Script(String),
    Macro(Vec<u8>),
}

/// A single waypoint in a hiking/patrol path.
#[derive(
    Debug,
    Clone,
    Serialize,
    Deserialize,
    robin_state_hash_derive::StateHash,
    bitcode::Encode,
    bitcode::Decode,
)]
pub struct RawWaypoint {
    pub x: i16,
    pub y: i16,
    pub sector: u16,
    pub level: u16,
    pub command: WaypointCommand,
}

/// A hiking/patrol path consisting of ordered waypoints.
#[derive(
    Debug,
    Clone,
    Serialize,
    Deserialize,
    robin_state_hash_derive::StateHash,
    bitcode::Encode,
    bitcode::Decode,
)]
pub struct RawHikingPath {
    pub waypoints: Vec<RawWaypoint>,
}

/// A mission mobile element. Released Robin Hood data uses these records for
/// the five horse-cart/chariot animations; the broader Spellbound mobile
/// subsystem (hookable trailers, barrels, trains, and embedded sight
/// obstacles) is not present in shipped missions.
#[derive(
    Debug,
    Clone,
    Serialize,
    Deserialize,
    robin_state_hash_derive::StateHash,
    bitcode::Encode,
    bitcode::Decode,
)]
pub struct RawMobileElement {
    pub sprites: Vec<RawElementFx>,
    pub motion_polygon: SectorPolygon,
    /// Legacy editor anchor serialized before the hook/barrel flags. The original-game
    /// loader reads these values but does not use them for placement.
    pub editor_anchor: (i16, i16),
    pub hook_point: Option<(i16, i16)>,
    pub barrel_point: Option<(i16, i16)>,
    pub path_index: u16,
    pub start_waypoint: u32,
    /// Serialized by the editor but likewise unused by the original-game loader.
    pub stop_waypoint: i32,
    pub obstacle_index: u16,
}

/// Data loaded from a proto-level file (.rhp).
#[derive(
    Debug,
    Clone,
    Copy,
    PartialEq,
    Eq,
    Serialize,
    Deserialize,
    robin_state_hash_derive::StateHash,
    bitcode::Encode,
    bitcode::Decode,
)]
pub enum ProtoElementChunk {
    Animation,
    Patch,
}

/// Source order of proto chunks which construct sectors or
/// gates in the original game. The v48 save stream omits the sizes of
/// those arrays, so preserving this order is required to reconstruct their
/// exact serialization topology.
#[derive(
    Debug,
    Clone,
    Copy,
    PartialEq,
    Eq,
    Serialize,
    Deserialize,
    robin_state_hash_derive::StateHash,
    bitcode::Encode,
    bitcode::Decode,
)]
pub enum ProtoGridChunk {
    Patch,
    Motion,
    Sight,
    /// Elevation lines share the original game's per-layer line-reference space.
    Bond,
    Material,
    Lift,
    Building,
    Light,
    Jump,
}

/// On-disk order of mission chunks which extend the original game's grid arrays.
#[derive(
    Debug,
    Clone,
    Copy,
    PartialEq,
    Eq,
    Serialize,
    Deserialize,
    robin_state_hash_derive::StateHash,
    bitcode::Encode,
    bitcode::Decode,
)]
pub enum MissionGridChunk {
    Tactic,
    Script,
    Patch,
}

/// Source order of mission chunks which construct game elements.
#[derive(
    Debug,
    Clone,
    Copy,
    PartialEq,
    Eq,
    Serialize,
    Deserialize,
    robin_state_hash_derive::StateHash,
    bitcode::Encode,
    bitcode::Decode,
)]
pub enum MissionElementChunk {
    Element,
    Scroll,
    Bonus,
    Mobile,
    Patch,
}

/// Source order of groups nested inside the mission ELEMENT chunk.
#[derive(
    Debug,
    Clone,
    Copy,
    PartialEq,
    Eq,
    Serialize,
    Deserialize,
    robin_state_hash_derive::StateHash,
    bitcode::Encode,
    bitcode::Decode,
)]
pub enum MissionElementGroup {
    Civilian,
    Soldier,
    BeamMe,
    Target,
    PcToRescue,
    Animal,
}

#[derive(
    Debug,
    Clone,
    Serialize,
    Deserialize,
    robin_state_hash_derive::StateHash,
    bitcode::Encode,
    bitcode::Decode,
)]
pub struct LoadedProtoLevel {
    pub format: LevelFormat,
    pub misc: Option<ProtoMisc>,
    /// Source-file order of chunks that create script/render entities.
    #[serde(default)]
    pub element_chunk_order: Vec<ProtoElementChunk>,
    /// Exact source order for non-self-describing legacy grid topology.
    #[serde(default)]
    pub grid_chunk_order: Vec<ProtoGridChunk>,
    pub patches: Vec<RawPatch>,
    pub animations: Vec<RawElementFx>,
    pub material_sectors: Vec<RawMaterialSector>,
    pub light_sectors: Vec<RawLightSector>,
    pub elevation_lines: Vec<RawElevationLine>,
    pub masks: Vec<RawMask>,
    pub sight_obstacles: Vec<RawSightObstacle>,
    /// Subset of `material_sectors` indices that the SIGHT chunk flags
    /// as runtime-active. Only
    /// material sectors listed here participate in spatial material
    /// queries (footstep lookup, water/hole impact detection); sectors
    /// present in CHUNK_MATERIAL but missing from this list exist only
    /// as per-obstacle `material_indices` references in obstacle
    /// proto data.
    pub sight_material_indices: Vec<u16>,
    pub sound_sources: Vec<RawSoundSource>,
    pub jump_zones: Vec<RawJumpZone>,
    pub jump_line_pairs: Vec<RawJumpLinePair>,
    pub lifts: Vec<RawLift>,
    pub buildings: Vec<RawBuildingEntry>,
    pub motion_data: Option<RawMotionData>,
}

/// Data loaded from a mission file (.rhm).
#[derive(
    Debug,
    Clone,
    Serialize,
    Deserialize,
    robin_state_hash_derive::StateHash,
    bitcode::Encode,
    bitcode::Decode,
)]
pub struct LoadedMission {
    pub format: LevelFormat,
    /// Spellforge record names in each authored group's slot order.
    #[serde(default)]
    pub record_names: std::collections::BTreeMap<String, Vec<String>>,
    /// Rust-authored geometry-only missions need a vacant slot zero because
    /// their AI handles use zero as the null sentinel.
    #[serde(default)]
    pub reserve_null_ai_handle: bool,
    /// Instantiate every authored spawn slot using its explicit character profile.
    #[serde(default)]
    pub authored_spawn_roster: bool,
    pub header: MissionHeader,
    /// Exact source order for chunks which append to legacy grid arrays.
    #[serde(default)]
    pub grid_chunk_order: Vec<MissionGridChunk>,
    /// Exact source order for chunks which append to the element collection.
    #[serde(default)]
    pub element_chunk_order: Vec<MissionElementChunk>,
    /// Exact group order inside the ELEMENT chunk.
    #[serde(default)]
    pub element_group_order: Vec<MissionElementGroup>,
    pub beam_mes: Vec<BeamMe>,
    pub soldiers: Vec<RawSoldier>,
    pub civilians: Vec<RawCivilian>,
    pub targets: Vec<RawTarget>,
    pub bonuses: Vec<RawBonus>,
    pub pcs_to_rescue: Vec<RawPcRescue>,
    pub scrolls: Vec<RawScroll>,
    /// Mission-level patches (from PATCH_2/POUF chunk).
    pub mission_patches: Vec<RawPatch>,
    /// Building tenants (from GUYS/CAVE chunk).
    pub building_tenants: Vec<RawBuildingTenants>,
    /// Script objects (from SCRP/GULP chunk).
    pub script_objects: Option<RawScriptObjects>,
    /// Hiking/patrol paths (from PWAY/RAIL chunk).
    pub hiking_paths: Vec<RawHikingPath>,
    /// Moving cart/chariot elements (from CART/TING chunk).
    pub mobile_elements: Vec<RawMobileElement>,
    /// AI tactic data (from AI /HIRN chunk).
    pub tactic_data: Option<RawTacticData>,
    /// Optional Rust-authored time limit. Legacy RHM missions leave this empty.
    #[serde(default)]
    pub timed_mission: Option<TimedMissionDefinition>,
    /// Active-play-time ambience cues. Legacy RHM missions leave this empty.
    #[serde(default)]
    pub ambience_schedule: Vec<AmbienceScheduleCue>,
}

/// Complete loaded level (proto-level + mission).
#[derive(
    Debug,
    Clone,
    Serialize,
    Deserialize,
    robin_state_hash_derive::StateHash,
    bitcode::Encode,
    bitcode::Decode,
)]
pub struct LoadedLevel {
    pub proto: LoadedProtoLevel,
    pub mission: LoadedMission,
    /// Rust-port diplomacy authoring. Legacy binary levels leave this unset
    /// and retain the original different-camp-is-hostile behavior.
    #[serde(default)]
    pub diplomacy: Option<crate::diplomacy::DiplomacyDefinition>,
}

/// Datadir-relative path of the hackable JSON level descriptor for a mission.
pub fn hackable_level_descriptor_path(mission_filename: &str) -> String {
    format!("Data/Levels/{mission_filename}.level.json")
}

/// Whether a hackable JSON level descriptor exists for this mission in the
/// primary datadir or any registered overlay.
pub fn hackable_level_exists(mission_filename: &str) -> bool {
    let path = hackable_level_descriptor_path(mission_filename);
    crate::sbfile::global_file_system()
        .try_exists(&path)
        .unwrap_or_else(|error| panic!("cannot inspect level descriptor {path:?}: {error:?}"))
}

/// Inspect an explicit native export using the same captured resource authority as loading.
pub fn native_mission_source_with_files(
    mission: &str,
    files: &crate::sbfile::SbFileSystem,
) -> Result<Option<NativeMissionSource>, String> {
    Ok(hackable_descriptor_with_files(mission, files)?.and_then(|level| level.native_mission))
}

/// Read the mounted descriptor used by the picker and direct launch checks.
pub fn hackable_descriptor_with_files(
    mission: &str,
    files: &crate::sbfile::SbFileSystem,
) -> Result<Option<HackableLevelDescriptor>, String> {
    let path = hackable_level_descriptor_path(mission);
    if !files
        .try_exists(&path)
        .map_err(|e| format!("probe {path}: {e}"))?
    {
        return Ok(None);
    }
    let bytes = files
        .read_all(&path)
        .map_err(|e| format!("read {path}: {e}"))?;
    let descriptor: HackableLevelDescriptor =
        serde_json::from_slice(&bytes).map_err(|e| format!("invalid {path}: {e}"))?;
    Ok(Some(descriptor))
}

/// Editable geometry source for a hackable JSON level.
///
/// This deliberately describes gameplay geometry rather than mirroring the
/// legacy RHP/RHM serialization. It is loaded through the normal datadir
/// overlay and expanded into the same raw structs as an original level.
#[derive(Debug, Clone, Serialize, Deserialize, bitcode::Encode, bitcode::Decode)]
#[serde(try_from = "HackableLevelDescriptorInput")]
pub struct HackableLevelDescriptor {
    /// This level depends on assets omitted from the demo editions.
    #[serde(default, skip_serializing_if = "std::ops::Not::not")]
    pub requires_full_game: bool,
    /// Exact source-backed mission; absent for unscripted geometry sandboxes.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub native_mission: Option<NativeMissionSource>,
    /// Display name shown in menus; falls back to the mission filename.
    #[serde(default)]
    pub title: Option<String>,
    pub map_filename: String,
    /// Spawn authored NPCs fully revealed rather than as fog silhouettes.
    #[serde(default)]
    pub reveal_all: bool,
    pub walkable_polygon: Vec<(i16, i16)>,
    #[serde(default)]
    pub volumes: Vec<HackableLevelVolume>,
    /// Geometry compiled from placed asset-local definitions. Replaces the
    /// simple rectangle/volume navigation when present.
    #[serde(default)]
    pub asset_geometry: Option<CompiledAssetGeometry>,
    #[serde(default)]
    pub soldiers: Vec<HackableSoldier>,
    /// Authored mission slots for player characters.
    #[serde(default)]
    pub spawn_points: Vec<HackableSpawnPoint>,
    #[serde(default)]
    pub pcs: Vec<HackablePc>,
    /// Optional gameplay time limit for this mission.
    #[serde(default)]
    pub timed_mission: Option<TimedMissionDefinition>,
    /// Ordered ambience changes measured in active gameplay seconds.
    #[serde(default)]
    pub ambience_schedule: Vec<AmbienceScheduleCue>,
    /// Optional symmetric relationship matrix and player coalition.
    #[serde(default)]
    pub diplomacy: Option<crate::diplomacy::DiplomacyDefinition>,
}

// Read compatibility is confined to this input shape; serialization uses spawn_points.
#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct HackableLevelDescriptorInput {
    #[serde(default)]
    requires_full_game: bool,
    #[serde(default)]
    native_mission: Option<NativeMissionSource>,
    /// Display name shown in menus; falls back to the mission filename.
    #[serde(default)]
    title: Option<String>,
    map_filename: String,
    #[serde(default)]
    spawn: Option<(i16, i16)>,
    /// Whether to create the ordinary player-controlled beam-me PC.
    #[serde(default)]
    spawn_player: Option<bool>,
    /// Spawn authored NPCs fully revealed rather than as fog silhouettes.
    #[serde(default)]
    reveal_all: bool,
    walkable_polygon: Vec<(i16, i16)>,
    #[serde(default)]
    volumes: Vec<HackableLevelVolume>,
    /// Geometry compiled from placed asset-local definitions. Replaces the
    /// simple rectangle/volume navigation when present.
    #[serde(default)]
    asset_geometry: Option<CompiledAssetGeometry>,
    #[serde(default)]
    soldiers: Vec<HackableSoldier>,
    /// Authored mission slots for player characters.
    #[serde(default)]
    spawn_points: Option<Vec<HackableSpawnPoint>>,
    #[serde(default)]
    pcs: Vec<HackablePc>,
    /// Optional gameplay time limit for this mission.
    #[serde(default)]
    timed_mission: Option<TimedMissionDefinition>,
    /// Ordered ambience changes measured in active gameplay seconds.
    #[serde(default)]
    ambience_schedule: Vec<AmbienceScheduleCue>,
    /// Optional symmetric relationship matrix and player coalition.
    #[serde(default)]
    diplomacy: Option<crate::diplomacy::DiplomacyDefinition>,
}

impl TryFrom<HackableLevelDescriptorInput> for HackableLevelDescriptor {
    type Error = String;

    fn try_from(input: HackableLevelDescriptorInput) -> Result<Self, Self::Error> {
        let spawn_points = if input.native_mission.is_some() {
            if input.spawn.is_some()
                || input.spawn_player.is_some()
                || input
                    .spawn_points
                    .as_ref()
                    .is_some_and(|rows| !rows.is_empty())
            {
                return Err("native mission source cannot mix sandbox spawn authoring".into());
            }
            Vec::new()
        } else if let Some(points) = input.spawn_points {
            points
        } else if input.spawn_player.unwrap_or(true) {
            if input.asset_geometry.is_some() {
                return Err("compiled maps do not define player spawns; use spawn_points".into());
            }
            let position = input
                .spawn
                .ok_or("player spawning requires a mission spawn position")?;
            vec![HackableSpawnPoint {
                position,
                profile: None,
                direction: 0,
                sector: 0,
                layer: 0,
                projection_area: None,
            }]
        } else {
            Vec::new()
        };
        Ok(Self {
            requires_full_game: input.requires_full_game,
            native_mission: input.native_mission,
            title: input.title,
            map_filename: input.map_filename,
            reveal_all: input.reveal_all,
            walkable_polygon: input.walkable_polygon,
            volumes: input.volumes,
            asset_geometry: input.asset_geometry,
            soldiers: input.soldiers,
            spawn_points,
            pcs: input.pcs,
            timed_mission: input.timed_mission,
            ambience_schedule: input.ambience_schedule,
            diplomacy: input.diplomacy,
        })
    }
}

#[derive(Debug, Clone, Serialize, Deserialize, bitcode::Encode, bitcode::Decode)]
#[serde(deny_unknown_fields)]
pub struct CompiledAssetGeometry {
    #[serde(default)]
    pub warnings: Vec<String>,
    /// Asset-owned animated scenery, separate from mission actor placement.
    #[serde(default)]
    pub animations: Vec<RawElementFx>,
    pub motion_data: RawMotionData,
    #[serde(default)]
    pub lifts: Vec<RawLift>,
    #[serde(default)]
    pub buildings: Vec<RawBuildingEntry>,
    pub sight_obstacles: Vec<RawSightObstacle>,
    /// Boundaries which update an actor's receiving plane during movement.
    #[serde(default)]
    pub elevation_lines: Vec<RawElevationLine>,
    #[serde(default)]
    pub masks: Vec<RawMask>,
    #[serde(default)]
    pub material_sectors: Vec<RawMaterialSector>,
    #[serde(default)]
    pub sight_material_indices: Vec<u16>,
    #[serde(default)]
    pub map_settings: Option<CompiledMapSettings>,
    #[serde(default)]
    pub sound_sources: Vec<RawSoundSource>,
    #[serde(default)]
    pub light_sectors: Vec<RawLightSector>,
    pub doors: Vec<RawDoor>,
    #[serde(default)]
    pub movement_transitions: Vec<CompiledMovementTransition>,
    #[serde(default)]
    pub jump_zones: Vec<RawJumpZone>,
    #[serde(default)]
    pub jump_line_pairs: Vec<RawJumpLinePair>,
}

#[derive(Debug, Clone, Serialize, Deserialize, bitcode::Encode, bitcode::Decode)]
#[serde(deny_unknown_fields)]
pub struct CompiledMovementTransition {
    pub id: String,
    /// Placed asset members represented by this single switch.
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub aliases: Vec<String>,
    /// The map's paired image resources may be this transition's only effect.
    #[serde(default)]
    pub has_appearance: bool,
    pub waypoint: (i16, i16),
    pub sector: u16,
    pub layer: u16,
    pub active: bool,
    pub definitive: bool,
    pub apply_polygon: SectorPolygon,
    pub no_apply_polygon: SectorPolygon,
    pub motion_changes: Vec<PatchMotionChange>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub initial_sight: Vec<u16>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub applied_sight: Vec<u16>,
    /// Indices into the compiled mask array; converted to native per-layer references.
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub initial_masks: Vec<u16>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub applied_masks: Vec<u16>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub door_links: Option<CompiledTransitionDoors>,
}

#[derive(Debug, Clone, Serialize, Deserialize, bitcode::Encode, bitcode::Decode)]
#[serde(deny_unknown_fields)]
pub struct CompiledTransitionDoors {
    pub mode: CompiledDoorLinkMode,
    pub indices: Vec<u16>,
}

#[derive(
    Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize, bitcode::Encode, bitcode::Decode,
)]
#[serde(rename_all = "kebab-case")]
pub enum CompiledDoorLinkMode {
    TriggerTransition,
    SwapRights,
}

#[derive(Debug, Clone, Serialize, Deserialize, bitcode::Encode, bitcode::Decode)]
#[serde(deny_unknown_fields)]
pub struct CompiledMapSettings {
    pub forest_level: bool,
    pub default_material: u8,
}

/// Author-facing timed-mission rules for hackable JSON levels.
#[derive(
    Debug,
    Clone,
    Serialize,
    Deserialize,
    robin_state_hash_derive::StateHash,
    bitcode::Encode,
    bitcode::Decode,
)]
#[serde(deny_unknown_fields)]
pub struct TimedMissionDefinition {
    /// Whole active-play seconds before an ordinary mission loss.
    pub limit_seconds: u32,
    /// When a `final_only` tracker becomes visible.
    #[serde(default = "default_timed_warning_seconds")]
    pub warning_seconds: u32,
    /// Mission preference; the player's graphics setting remains the final
    /// local visibility gate.
    #[serde(default)]
    pub countdown: robin_engine_types::mission_environment::MissionCountdownMode,
}

fn default_timed_warning_seconds() -> u32 {
    60
}

/// One author-facing runtime ambience cue.
#[derive(
    Debug,
    Clone,
    Serialize,
    Deserialize,
    robin_state_hash_derive::StateHash,
    bitcode::Encode,
    bitcode::Decode,
)]
#[serde(deny_unknown_fields)]
pub struct AmbienceScheduleCue {
    /// Active-play seconds from mission start.
    pub at_seconds: u32,
    pub ambiance: robin_engine_types::mission_environment::Ambiance,
    /// Lighting crossfade duration. Gameplay perception, ambience-filtered
    /// sound and background art switch on the cue boundary.
    #[serde(default)]
    pub transition_seconds: u32,
}

#[derive(Debug, Clone, Serialize, Deserialize, bitcode::Encode, bitcode::Decode)]
#[serde(deny_unknown_fields)]
pub struct HackableSoldier {
    pub position: (i16, i16),
    pub profile: HackableSoldierProfile,
    pub allegiance: u16,
    #[serde(default)]
    pub direction: u32,
    #[serde(default)]
    pub sector: u16,
    #[serde(default)]
    pub layer: u16,
    #[serde(default)]
    pub projection_area: Option<u16>,
    #[serde(default)]
    pub command_interface: CommandInterface,
    #[serde(default)]
    pub mission_role: MissionRole,
    #[serde(default)]
    pub combat_stance: CombatStance,
}

#[derive(Debug, Clone, Serialize, Deserialize, bitcode::Encode, bitcode::Decode)]
#[serde(untagged)]
pub enum HackableSoldierProfile {
    Identifier(String),
    LegacyIndex(u32),
}

#[derive(Debug, Clone, Serialize, Deserialize, bitcode::Encode, bitcode::Decode)]
#[serde(deny_unknown_fields)]
pub struct HackableSpawnPoint {
    pub position: (i16, i16),
    /// Omit to let the campaign roster fill this slot.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub profile: Option<u32>,
    #[serde(default)]
    pub direction: u32,
    #[serde(default)]
    pub sector: u16,
    #[serde(default)]
    pub layer: u16,
    #[serde(default)]
    pub projection_area: Option<u16>,
}

#[derive(Debug, Clone, Serialize, Deserialize, bitcode::Encode, bitcode::Decode)]
#[serde(deny_unknown_fields)]
pub struct HackablePc {
    pub position: (i16, i16),
    pub profile: u32,
    pub allegiance: u16,
    #[serde(default)]
    pub direction: u32,
    #[serde(default)]
    pub decision_policy: Option<DecisionPolicy>,
    #[serde(default)]
    pub command_interface: Option<CommandInterface>,
    #[serde(default)]
    pub mission_role: Option<MissionRole>,
    #[serde(default)]
    pub combat_stance: Option<CombatStance>,
    /// Deprecated compatibility spelling. New descriptors should use
    /// `decision_policy: "enemy_ai"`.
    #[serde(default)]
    pub autonomous: Option<bool>,
    /// Deprecated compatibility spelling. New descriptors should use
    /// `combat_stance: "aggressive"`.
    #[serde(default)]
    pub aggressive_combat: Option<bool>,
    /// Soldier profile used only for AI decision parameters. The PC retains
    /// its own character sprite, weapon, health, and combat skill.
    #[serde(default)]
    pub ai_profile: Option<String>,
    #[serde(default)]
    pub playable: bool,
}

/// The one defaulting policy shared by descriptor validation and construction.
#[derive(Debug, Clone, Copy, Serialize, Deserialize)]
struct ResolvedHackablePcPolicy {
    decision_policy: DecisionPolicy,
    command_interface: CommandInterface,
    combat_stance: CombatStance,
    mission_role: MissionRole,
}

impl HackablePc {
    fn resolved_policy(&self) -> ResolvedHackablePcPolicy {
        let decision_policy = self
            .decision_policy
            .unwrap_or(if self.autonomous.unwrap_or(false) {
                DecisionPolicy::EnemyAi
            } else if self.playable {
                DecisionPolicy::PlayerDirected
            } else {
                DecisionPolicy::Scripted
            });
        ResolvedHackablePcPolicy {
            decision_policy,
            command_interface: self.command_interface.unwrap_or(
                if decision_policy == DecisionPolicy::PlayerDirected || self.playable {
                    CommandInterface::HeroActions
                } else {
                    CommandInterface::None
                },
            ),
            combat_stance: self.combat_stance.unwrap_or(
                if self.aggressive_combat.unwrap_or(false) {
                    CombatStance::Aggressive
                } else {
                    CombatStance::Defensive
                },
            ),
            mission_role: self.mission_role.unwrap_or(if self.playable {
                MissionRole::PlayerParty
            } else if decision_policy == DecisionPolicy::EnemyAi {
                MissionRole::Combatant
            } else {
                MissionRole::RescueTarget
            }),
        }
    }
}

const fn default_scripted_decision_policy() -> DecisionPolicy {
    DecisionPolicy::Scripted
}

const fn default_rescue_mission_role() -> MissionRole {
    MissionRole::RescueTarget
}

/// One simplified, convex architectural volume in a hackable level descriptor.
#[derive(Debug, Clone, Serialize, Deserialize, bitcode::Encode, bitcode::Decode)]
#[serde(deny_unknown_fields)]
pub struct HackableLevelVolume {
    pub name: String,
    pub footprint: Vec<(i16, i16)>,
    pub z_bottom: f32,
    pub z_top: f32,
    #[serde(default)]
    pub motion_blocking: bool,
    #[serde(default)]
    pub opaque: bool,
    /// Deprecated authoring hint retained for descriptor compatibility.
    /// Sprite occlusion comes exclusively from the continuous depth map.
    #[serde(default)]
    pub occludes_sprites: bool,
}

impl LoadedLevel {
    /// Expand a hackable JSON level descriptor into normal level structs.
    ///
    /// Hackable levels have no legacy `.rhp`/`.rhm` authoring source, so
    /// their minimum playable topology is expressed directly in the same
    /// decoded structs those files normally produce. The trailing empty
    /// layer is the lift layer required by the original motion-layout
    /// convention.
    /// Load source-backed missions through the same pinned preparation reader as their assets.
    pub fn hackable_from_json_with_reader(
        bytes: &[u8],
        read: &mut impl FnMut(&str) -> Result<Vec<u8>, String>,
    ) -> Result<Self, String> {
        let descriptor: HackableLevelDescriptor = serde_json::from_slice(bytes)
            .map_err(|error| format!("invalid hackable level descriptor: {error}"))?;
        let Some(source) = descriptor.native_mission.as_ref() else {
            return Self::hackable_from_json(bytes);
        };
        if descriptor.asset_geometry.is_some()
            || !descriptor.volumes.is_empty()
            || !descriptor.soldiers.is_empty()
            || !descriptor.pcs.is_empty()
            || !descriptor.spawn_points.is_empty()
            || descriptor.timed_mission.is_some()
            || !descriptor.ambience_schedule.is_empty()
            || descriptor.diplomacy.is_some()
            || descriptor.reveal_all
        {
            return Err("native source topology cannot mix sandbox gameplay overrides".into());
        }
        if !descriptor.map_filename.starts_with("editor-") {
            return Err("native mission export requires a namespaced map identity".into());
        }
        let mut loaded = source.load(read)?;
        // Only the baked background resource is namespaced; script/topology slots stay intact.
        loaded.mission.header.map_filename = descriptor.map_filename;
        Ok(loaded)
    }

    pub fn hackable_from_json(bytes: &[u8]) -> Result<Self, String> {
        let descriptor: HackableLevelDescriptor = serde_json::from_slice(bytes)
            .map_err(|error| format!("invalid hackable level descriptor: {error}"))?;
        if descriptor.native_mission.is_some() {
            return Err("native mission descriptor requires an explicit resource reader".into());
        }
        if let Some(timed) = descriptor.timed_mission.as_ref() {
            if timed.limit_seconds == 0 {
                return Err("timed_mission.limit_seconds must be greater than zero".to_owned());
            }
            if timed.warning_seconds > timed.limit_seconds {
                return Err(format!(
                    "timed_mission.warning_seconds ({}) exceeds limit_seconds ({})",
                    timed.warning_seconds, timed.limit_seconds
                ));
            }
            timed
                .limit_seconds
                .checked_mul(25)
                .ok_or_else(|| "timed_mission.limit_seconds is too large".to_owned())?;
        }
        let mut previous_cue = None;
        for (index, cue) in descriptor.ambience_schedule.iter().enumerate() {
            cue.at_seconds
                .checked_mul(25)
                .ok_or_else(|| format!("ambience_schedule[{index}].at_seconds is too large"))?;
            cue.transition_seconds.checked_mul(25).ok_or_else(|| {
                format!("ambience_schedule[{index}].transition_seconds is too large")
            })?;
            if previous_cue.is_some_and(|previous| cue.at_seconds <= previous) {
                return Err(format!(
                    "ambience_schedule must be strictly ordered; cue {index} at {}s does not follow the previous cue",
                    cue.at_seconds
                ));
            }
            previous_cue = Some(cue.at_seconds);
        }
        if descriptor.walkable_polygon.len() < 3 {
            return Err("walkable_polygon must contain at least three points".to_owned());
        }
        if descriptor.asset_geometry.is_none() {
            for (index, spawn) in descriptor.spawn_points.iter().enumerate() {
                if spawn.sector != 0
                    || spawn.layer != 0
                    || spawn.projection_area.is_some_and(|area| area != u16::MAX)
                {
                    return Err(format!(
                        "spawn_points[{index}] references an invalid motion area"
                    ));
                }
            }
            for (index, soldier) in descriptor.soldiers.iter().enumerate() {
                if soldier.sector != 0
                    || soldier.layer != 0
                    || soldier.projection_area.is_some_and(|area| area != u16::MAX)
                {
                    return Err(format!(
                        "soldiers[{index}] references an invalid motion area"
                    ));
                }
            }
        }
        for (index, pc) in descriptor.pcs.iter().enumerate() {
            if let (Some(policy), Some(legacy_autonomous)) = (pc.decision_policy, pc.autonomous)
                && (policy == DecisionPolicy::EnemyAi) != legacy_autonomous
            {
                return Err(format!(
                    "pcs[{index}] has conflicting decision_policy and deprecated autonomous fields"
                ));
            }
            if let (Some(stance), Some(legacy_aggressive)) =
                (pc.combat_stance, pc.aggressive_combat)
                && (stance == CombatStance::Aggressive) != legacy_aggressive
            {
                return Err(format!(
                    "pcs[{index}] has conflicting combat_stance and deprecated aggressive_combat fields"
                ));
            }
            let ResolvedHackablePcPolicy {
                decision_policy: policy,
                command_interface: commands,
                ..
            } = pc.resolved_policy();
            let valid_pair = matches!(
                (policy, commands),
                (
                    DecisionPolicy::PlayerDirected,
                    CommandInterface::HeroActions
                ) | (DecisionPolicy::EnemyAi, CommandInterface::None)
                    | (DecisionPolicy::EnemyAi, CommandInterface::TacticalOrders)
                    | (DecisionPolicy::Scripted, CommandInterface::None)
            );
            // TODO: allow FriendlyAi on hero bodies once the friendly brain
            // no longer assumes the civilian macro/state family.
            if !valid_pair {
                return Err(format!(
                    "pcs[{index}] has incompatible decision_policy {policy:?} and command_interface {commands:?}"
                ));
            }
        }
        for volume in &descriptor.volumes {
            if volume.footprint.len() < 3 {
                return Err(format!(
                    "volume {:?} must contain at least three footprint points",
                    volume.name
                ));
            }
            if volume.z_top <= volume.z_bottom {
                return Err(format!(
                    "volume {:?} has invalid height range {}..{}",
                    volume.name, volume.z_bottom, volume.z_top
                ));
            }
        }

        let mut level = Self::empty();
        level.diplomacy = descriptor.diplomacy.clone();
        level.mission.reserve_null_ai_handle = true;
        level.proto.grid_chunk_order = vec![ProtoGridChunk::Sight, ProtoGridChunk::Motion];
        let motion_obstacles = descriptor
            .volumes
            .iter()
            .filter(|volume| volume.motion_blocking)
            .map(|volume| RawMotionObstacle {
                precise_polygon: Vec::new(),
                // Static authored geometry is active in every state.
                state_id: 0,
                polygon: SectorPolygon {
                    points: volume.footprint.clone(),
                },
            })
            .collect();
        level.proto.motion_data = Some(RawMotionData {
            legacy_navigation: false,
            layers: vec![
                vec![RawMotionArea {
                    precise_polygon: Vec::new(),
                    is_lift: false,
                    state_id: 0,
                    polygon: SectorPolygon {
                        points: descriptor.walkable_polygon,
                    },
                    skeleton_segments: Vec::new(),
                    flags: 0,
                    obstacles: motion_obstacles,
                }],
                Vec::new(),
            ],
            graph_bytes: Vec::new(),
        });
        for volume in descriptor.volumes {
            if !volume.opaque {
                continue;
            }
            level.proto.sight_obstacles.push(RawSightObstacle {
                initial_active: None,
                projection_plane: None,
                points: volume
                    .footprint
                    .iter()
                    .map(|&(x, y)| RawObstaclePoint {
                        x: f32::from(x),
                        y: f32::from(y),
                        z_bottom: volume.z_bottom,
                        z_top: volume.z_top,
                    })
                    .collect(),
                projection_area: None,
                opaque: volume.opaque,
                solid: volume.motion_blocking,
                mouse: volume.motion_blocking,
                show_shadow_polygon: false,
                default_material: 0,
                material_indices: Vec::new(),
            });
        }
        level.mission.header = MissionHeader {
            control_crc: 0,
            ambiance: 1,
            map_filename: descriptor.map_filename,
            mission_profile_id: 0,
        };
        level.mission.element_chunk_order = vec![MissionElementChunk::Element];
        level.mission.element_group_order = Vec::new();
        if !descriptor.spawn_points.is_empty() {
            level.mission.authored_spawn_roster = descriptor
                .spawn_points
                .iter()
                .any(|point| point.profile.is_some());
            level
                .mission
                .element_group_order
                .push(MissionElementGroup::BeamMe);
            level.mission.beam_mes = descriptor
                .spawn_points
                .into_iter()
                .enumerate()
                .map(|(index, spawn)| {
                    Ok(BeamMe {
                        position: MapPoint::new(
                            f32::from(spawn.position.0),
                            f32::from(spawn.position.1),
                        ),
                        direction: spawn.direction,
                        action: 0,
                        projection_area: spawn.projection_area.unwrap_or(u16::MAX),
                        sector: spawn.sector,
                        layer: spawn.layer,
                        material: 0,
                        action_required: BeamMeActions::default(),
                        index: u16::try_from(index).map_err(|_| "too many spawn_points")?,
                        script: None,
                        required_pc: 0,
                        profile_override: spawn.profile,
                        robin_role: false,
                    })
                })
                .collect::<Result<Vec<_>, String>>()?;
        }
        if !descriptor.soldiers.is_empty() {
            level
                .mission
                .element_group_order
                .push(MissionElementGroup::Soldier);
        }
        let reveal_all = descriptor.reveal_all;
        level.mission.soldiers = descriptor
            .soldiers
            .into_iter()
            .map(|soldier| {
                Ok(RawSoldier {
                    position_x: soldier
                        .position
                        .0
                        .try_into()
                        .map_err(|_| "hackable soldier x must be non-negative")?,
                    position_y: soldier
                        .position
                        .1
                        .try_into()
                        .map_err(|_| "hackable soldier y must be non-negative")?,
                    direction: soldier.direction,
                    action: 0,
                    obstacle_index: soldier.projection_area.unwrap_or(u16::MAX),
                    sector: soldier.sector,
                    layer: soldier.layer,
                    material: 0,
                    profile_number: match &soldier.profile {
                        HackableSoldierProfile::LegacyIndex(index) => *index,
                        HackableSoldierProfile::Identifier(_) => 0,
                    },
                    profile_id: match soldier.profile {
                        HackableSoldierProfile::Identifier(identifier) => Some(identifier),
                        HackableSoldierProfile::LegacyIndex(_) => None,
                    },
                    allegiance: Some(soldier.allegiance),
                    command_interface: soldier.command_interface,
                    mission_role: soldier.mission_role,
                    combat_stance: soldier.combat_stance,
                    revealed: reveal_all,
                    tower_guard: false,
                    company_number: 0,
                    drunk_level: 0,
                    money: 0,
                    subordinate_ids: Vec::new(),
                    path_id: NO_HIKING_PATH_ID,
                    alert_path_id: NO_HIKING_PATH_ID,
                    script_class: None,
                })
            })
            .collect::<Result<Vec<_>, String>>()?;
        if !descriptor.pcs.is_empty() {
            level
                .mission
                .element_group_order
                .push(MissionElementGroup::PcToRescue);
        }
        level.mission.pcs_to_rescue = descriptor
            .pcs
            .into_iter()
            .map(|pc| {
                let ResolvedHackablePcPolicy {
                    decision_policy,
                    command_interface,
                    combat_stance,
                    mission_role,
                } = pc.resolved_policy();
                RawPcRescue {
                    position_x: pc.position.0,
                    position_y: pc.position.1,
                    direction: pc.direction,
                    action: 0,
                    obstacle_index: u16::MAX,
                    sector: 0,
                    layer: 0,
                    material: 0,
                    profile_index: pc.profile,
                    allegiance: Some(pc.allegiance),
                    decision_policy,
                    command_interface,
                    mission_role,
                    combat_stance,
                    ai_profile: pc.ai_profile.clone(),
                    playable: pc.playable,
                    attributes: 0,
                    script_class: None,
                }
            })
            .collect();
        level.mission.timed_mission = descriptor.timed_mission;
        level.mission.ambience_schedule = descriptor.ambience_schedule;
        if let Some(mut geometry) = descriptor.asset_geometry {
            for door in geometry
                .doors
                .iter()
                .chain(geometry.lifts.iter().flat_map(|lift| &lift.doors))
                .chain(geometry.buildings.iter().flat_map(|entry| match entry {
                    RawBuildingEntry::Building { doors }
                    | RawBuildingEntry::StandaloneDoors { doors } => doors,
                }))
            {
                if door.approach_prepared && !matches!(door.door_type, 4 | 6) {
                    return Err("prepared approaches require a high wall door".into());
                }
                for requirement in &door.passage_states {
                    let area = geometry
                        .motion_data
                        .layers
                        .get(usize::from(requirement.layer))
                        .and_then(|areas| areas.get(usize::from(requirement.area)))
                        .ok_or("passage state requirement references a missing motion area")?;
                    let used = area
                        .obstacles
                        .iter()
                        .fold(0, |bits, obstacle| bits | obstacle.state_id);
                    let paired = ((used & 0x5555_5555) << 1) | ((used & 0xaaaa_aaaa) >> 1);
                    for &mask in &requirement.allowed_states {
                        if mask & !(used | paired) != 0 || mask & (mask >> 1) & 0x5555_5555 != 0 {
                            return Err(
                                "passage requirement has invalid obstacle-state bits".into()
                            );
                        }
                    }
                }
                if let Some(points) = &door.world_endpoints {
                    for (world, screen) in [
                        (points.inside, door.point_in),
                        (points.middle, door.point_mid),
                        (points.outside, door.point_out),
                    ] {
                        let [x, y, z] = world.map(f64::from);
                        if world.iter().any(|v| !v.is_finite())
                            || (x - f64::from(screen.0)).abs() > 1.0
                            || (y - z - f64::from(screen.1)).abs() > 1.0
                        {
                            return Err(
                                "door world endpoints differ from their projected identity".into(),
                            );
                        }
                    }
                }
            }
            if geometry.motion_data.layers.len() < 2 {
                return Err(
                    "asset geometry requires ordinary motion layers and a reserved lift layer"
                        .into(),
                );
            }
            let mut area_refs = std::collections::BTreeSet::new();
            let mut motion_states = std::collections::BTreeMap::new();
            let mut motion_area_indices = std::collections::BTreeMap::new();
            let mut lift_refs = std::collections::BTreeSet::new();
            let lift_layer = geometry.motion_data.layers.len() - 1;
            let mut sector = 0u16;
            for (layer, areas) in geometry.motion_data.layers.iter().enumerate() {
                for (area_index, area) in areas.iter().enumerate() {
                    if (layer == lift_layer && !area.is_lift)
                        || area.polygon.points.len() < 3
                        || area
                            .obstacles
                            .iter()
                            .any(|obstacle| obstacle.polygon.points.len() < 3)
                    {
                        return Err("invalid compiled asset motion area".into());
                    }
                    area_refs.insert((sector, layer as u16));
                    validate_precise_motion_polygon(&area.polygon, &area.precise_polygon)?;
                    for obstacle in &area.obstacles {
                        obstacle.validate_precise_polygon()?;
                    }
                    motion_area_indices.insert(sector, (layer, area_index));
                    motion_states.insert(
                        (sector, layer as u16),
                        area.obstacles
                            .iter()
                            .map(|o| o.state_id)
                            .collect::<Vec<_>>(),
                    );
                    if area.is_lift {
                        lift_refs.insert(sector);
                    }
                    sector = sector
                        .checked_add(
                            u16::try_from(1 + area.obstacles.len())
                                .map_err(|_| "too many asset obstacles")?,
                        )
                        .ok_or("too many asset sectors")?;
                }
            }
            if geometry.elevation_lines.is_empty() {
                geometry.elevation_lines = crate::compiled_elevation::derive(&geometry)?;
            }
            let lift_connections = crate::compiled_elevation::lift_connections(&geometry);
            for (index, line) in geometry.elevation_lines.iter().enumerate() {
                let [a, b] = line.map_endpoints();
                if a == b
                    || a.iter().chain(&b).any(|v| {
                        !v.is_finite() || *v < f32::from(i16::MIN) || *v > f32::from(i16::MAX)
                    })
                    || usize::from(line.layer) >= geometry.motion_data.layers.len()
                    || line.right_obstacle_index == line.left_obstacle_index
                {
                    return Err(format!("invalid compiled elevation line {index}"));
                }
                for receiver in [line.right_obstacle_index, line.left_obstacle_index] {
                    if receiver == u16::MAX {
                        continue;
                    }
                    let valid_receiver = geometry
                        .sight_obstacles
                        .get(usize::from(receiver))
                        .and_then(|obstacle| obstacle.projection_area)
                        .is_some_and(|(sector, layer)| {
                            area_refs.contains(&(sector, layer))
                                && (layer == line.layer
                                    || lift_connections.get(&(sector, layer)).is_some_and(
                                        |areas| {
                                            areas.iter().any(|&(sector, layer)| {
                                                layer == line.layer
                                                    && area_refs.contains(&(sector, layer))
                                            })
                                        },
                                    ))
                        });
                    if !valid_receiver {
                        return Err(format!(
                            "compiled elevation line {index} references an invalid receiving obstacle {receiver}"
                        ));
                    }
                }
            }
            let mut transition_ids = std::collections::BTreeSet::new();
            for (index, spawn) in level.mission.beam_mes.iter().enumerate() {
                if !area_refs.contains(&(spawn.sector, spawn.layer)) {
                    return Err(format!(
                        "spawn_points[{index}] references an invalid motion area"
                    ));
                }
                if spawn.projection_area != u16::MAX
                    && !geometry
                        .sight_obstacles
                        .get(usize::from(spawn.projection_area))
                        .is_some_and(|obstacle| {
                            obstacle.projection_area == Some((spawn.sector, spawn.layer))
                        })
                {
                    return Err(format!(
                        "spawn_points[{index}] references an invalid projection area"
                    ));
                }
            }
            for (index, soldier) in level.mission.soldiers.iter().enumerate() {
                if !area_refs.contains(&(soldier.sector, soldier.layer)) {
                    return Err(format!(
                        "soldiers[{index}] references an invalid motion area"
                    ));
                }
                if soldier.obstacle_index != u16::MAX
                    && !geometry
                        .sight_obstacles
                        .get(usize::from(soldier.obstacle_index))
                        .is_some_and(|obstacle| {
                            obstacle.projection_area == Some((soldier.sector, soldier.layer))
                        })
                {
                    return Err(format!(
                        "soldiers[{index}] references an invalid projection area"
                    ));
                }
            }
            let mask_refs = crate::compiled_masks::validate_compiled_masks(
                &geometry.masks,
                &geometry.motion_data,
                geometry.sight_obstacles.len(),
            )?;
            let mut transition_masks = std::collections::BTreeSet::new();
            let mut transition_sight = std::collections::BTreeSet::new();
            let mut transition_pairs = std::collections::BTreeMap::<(u16, u16), u32>::new();
            let non_lift_door_count = geometry.doors.len()
                + geometry
                    .buildings
                    .iter()
                    .map(|entry| match entry {
                        RawBuildingEntry::Building { doors }
                        | RawBuildingEntry::StandaloneDoors { doors } => doors.len(),
                    })
                    .sum::<usize>();
            let mut triggering_doors = std::collections::BTreeSet::new();
            for transition in &geometry.movement_transitions {
                if transition.id.is_empty()
                    || !transition_ids.insert(&transition.id)
                    || transition
                        .aliases
                        .iter()
                        .any(|alias| alias.is_empty() || !transition_ids.insert(alias))
                    || !motion_states.contains_key(&(transition.sector, transition.layer))
                    || (transition.motion_changes.is_empty()
                        && transition.initial_sight.is_empty()
                        && transition.applied_sight.is_empty()
                        && transition.initial_masks.is_empty()
                        && transition.applied_masks.is_empty()
                        && !transition.has_appearance
                        && transition.door_links.is_none())
                    || [&transition.apply_polygon, &transition.no_apply_polygon]
                        .iter()
                        .any(|p| !p.points.is_empty() && p.points.len() < 3)
                {
                    return Err("invalid compiled movement transition".into());
                }
                for index in transition
                    .initial_masks
                    .iter()
                    .chain(&transition.applied_masks)
                {
                    if usize::from(*index) >= mask_refs.len() || !transition_masks.insert(*index) {
                        return Err("invalid or multiply assigned transition mask binding".into());
                    }
                }
                if let Some(links) = &transition.door_links {
                    let mut seen = std::collections::BTreeSet::new();
                    if links.indices.is_empty()
                        || links.indices.iter().any(|index| {
                            usize::from(*index) >= non_lift_door_count
                                || !seen.insert(*index)
                                || (links.mode == CompiledDoorLinkMode::TriggerTransition
                                    && !triggering_doors.insert(*index))
                        })
                    {
                        return Err("invalid or multiply assigned transition door binding".into());
                    }
                }
                for index in transition
                    .initial_sight
                    .iter()
                    .chain(&transition.applied_sight)
                {
                    if geometry.sight_obstacles.get(usize::from(*index)).is_none() {
                        return Err("transition references missing sight obstacle".into());
                    }
                    if !transition_sight.insert(*index) {
                        return Err(
                            "invalid or multiply controlled transition sight obstacle".into()
                        );
                    }
                }
                for change in &transition.motion_changes {
                    let key = (change.sector, change.layer);
                    let Some(states) = motion_states.get(&key) else {
                        return Err("movement transition references missing area".into());
                    };
                    if change.changing_obstacle >= 16 {
                        return Err("movement transition bit pair exceeds u32".into());
                    }
                    let mask = 3u32 << (2 * change.changing_obstacle);
                    let assigned = transition_pairs.entry(key).or_default();
                    if *assigned & mask != 0 || !states.iter().any(|s| s & mask != 0) {
                        return Err("duplicate or unused movement transition binding".into());
                    }
                    *assigned |= mask;
                }
            }
            for (key, states) in &motion_states {
                let assigned = transition_pairs.get(key).copied().unwrap_or(0);
                if states
                    .iter()
                    .any(|&s| s & !assigned != 0 || (s != 0 && !s.is_power_of_two()))
                {
                    return Err(
                        "compiled movement obstacle has no independent transition binding".into(),
                    );
                }
            }
            // Building identities follow motion's out-of-map slot, materials and sight planes.
            let mut next_building_sector = usize::from(sector)
                + 1
                + geometry.material_sectors.len()
                + geometry
                    .sight_obstacles
                    .iter()
                    .filter(|o| o.projection_area.is_some())
                    .count();
            for entry in &geometry.buildings {
                let RawBuildingEntry::Building { doors } = entry else {
                    return Err("compiled interiors must be building entries".into());
                };
                let identity =
                    u16::try_from(next_building_sector).map_err(|_| "too many asset sectors")?;
                if doors.is_empty()
                    || doors.iter().any(|door| {
                        !matches!(door.door_type, 1 | 2)
                            || door.sector_in != identity
                            || usize::from(door.layer_in) != lift_layer
                            || !area_refs.contains(&(door.sector_out, door.layer_out))
                    })
                {
                    return Err("invalid asset interior entrance or sector reference".into());
                }
                area_refs.insert((identity, lift_layer as u16));
                next_building_sector += 1 + doors.len();
            }
            let mut defined_lifts = std::collections::BTreeSet::new();
            for lift in &geometry.lifts {
                if !lift_refs.contains(&lift.motion_area_index)
                    || !defined_lifts.insert(lift.motion_area_index)
                    || !(1..=3).contains(&lift.lift_type)
                    || !(0..=15).contains(&lift.direction)
                    || lift.doors.len() < 2
                    || !lift.doors.iter().any(|door| door.door_type == 5)
                    || match lift.endpoint_doors {
                        Some([low, high]) => {
                            low == high
                                || usize::from(low) >= lift.doors.len()
                                || usize::from(high) >= lift.doors.len()
                        }
                        None => {
                            lift.doors.iter().map(|door| door.point_out.1).min()
                                == lift.doors.iter().map(|door| door.point_out.1).max()
                        }
                    }
                    || lift.doors.iter().any(|door| {
                        !matches!(door.door_type, 4..=6)
                            || (door.approach_prepared && lift.lift_type != 3)
                            || door.sector_in != lift.motion_area_index
                            || !area_refs.contains(&(door.sector_in, door.layer_in))
                            || lift_refs.contains(&door.sector_out)
                    })
                {
                    return Err("invalid asset lift or unresolved lift connection".into());
                }
                if let Some(physical) = &lift.physical_navigation {
                    let &(layer, area) = motion_area_indices
                        .get(&lift.motion_area_index)
                        .ok_or("physical stair has no motion area")?;
                    physical.validate(lift, &geometry.motion_data.layers[layer][area])?;
                }
            }
            if lift_refs != defined_lifts {
                return Err("asset lift motion area has no traversal definition".into());
            }
            for door in geometry
                .doors
                .iter()
                .chain(geometry.lifts.iter().flat_map(|lift| &lift.doors))
                .chain(geometry.buildings.iter().flat_map(|entry| match entry {
                    RawBuildingEntry::Building { doors }
                    | RawBuildingEntry::StandaloneDoors { doors } => doors,
                }))
            {
                if !area_refs.contains(&(door.sector_in, door.layer_in))
                    || !area_refs.contains(&(door.sector_out, door.layer_out))
                    || (!door.door_sector.points.is_empty() && door.door_sector.points.len() < 3)
                {
                    return Err(
                        "asset door references a missing motion area or has no polygon".into(),
                    );
                }
            }
            if geometry.material_sectors.len() > 65536
                || geometry
                    .material_sectors
                    .iter()
                    .any(|region| region.material > 9 || region.polygon.points.len() < 3)
                || geometry
                    .sight_material_indices
                    .iter()
                    .any(|&index| usize::from(index) >= geometry.material_sectors.len())
            {
                return Err("invalid asset material geometry or unresolved reference".into());
            }
            for obstacle in &geometry.sight_obstacles {
                if let Some(points) = obstacle.projection_plane {
                    let [a, b, c] = points.map(|point| point.map(f64::from));
                    let u = std::array::from_fn::<_, 3, _>(|i| b[i] - a[i]);
                    let v = std::array::from_fn::<_, 3, _>(|i| c[i] - a[i]);
                    let normal = [
                        u[1] * v[2] - u[2] * v[1],
                        u[2] * v[0] - u[0] * v[2],
                        u[0] * v[1] - u[1] * v[0],
                    ];
                    if obstacle.projection_area.is_none()
                        || points.iter().flatten().any(|value| !value.is_finite())
                        || normal[2].abs() < 1e-8
                        || (normal[1] + normal[2]).abs() < 1e-8
                        || obstacle.points.iter().any(|point| {
                            let position = [point.x, point.y, point.z_top].map(f64::from);
                            let residual = (0..3)
                                .map(|i| normal[i] * (position[i] - a[i]))
                                .sum::<f64>()
                                / normal[2];
                            // Input coordinates have already been rounded to f32.
                            // Bound their accumulated quantization error, not gameplay queries.
                            let coordinate_tolerance = 8.
                                * f64::from(f32::EPSILON)
                                * position
                                    .iter()
                                    .chain(a.iter())
                                    .fold(1_f64, |m, v| m.max(v.abs()));
                            let tolerance = coordinate_tolerance
                                .max(receiving_plane_roundoff(points, position) / normal[2].abs());
                            point.z_top != point.z_bottom || residual.abs() > tolerance
                        })
                    {
                        return Err("invalid asset receiving plane".into());
                    }
                }
                if obstacle.points.len() < 3
                    || obstacle.points.iter().any(|p| {
                        !p.x.is_finite()
                            || !p.y.is_finite()
                            || !p.z_bottom.is_finite()
                            || !p.z_top.is_finite()
                            || p.z_top < p.z_bottom
                    })
                    || obstacle
                        .projection_area
                        .is_some_and(|area| !area_refs.contains(&area))
                    || obstacle
                        .material_indices
                        .iter()
                        .any(|&index| usize::from(index) >= geometry.material_sectors.len())
                {
                    return Err("invalid asset sight geometry or unresolved reference".into());
                }
            }
            level.proto.grid_chunk_order = vec![
                ProtoGridChunk::Motion,
                ProtoGridChunk::Material,
                ProtoGridChunk::Sight,
                ProtoGridChunk::Building,
                ProtoGridChunk::Lift,
            ];
            if geometry.light_sectors.iter().any(|light| {
                light.polygon.points.len() < 3
                    || !area_refs.iter().any(|&(_, layer)| layer == light.layer)
            }) {
                return Err("invalid asset light geometry or unresolved layer".into());
            }
            if !geometry.light_sectors.is_empty() {
                level.proto.grid_chunk_order.push(ProtoGridChunk::Light);
                level.proto.light_sectors = geometry.light_sectors;
            }
            let mut used_jump_zones = std::collections::BTreeSet::new();
            for pair in &geometry.jump_line_pairs {
                for line in [&pair.line1, &pair.line2] {
                    if usize::from(line.jump_zone_index) >= geometry.jump_zones.len()
                        || (line.point_a.0, line.point_a.1) == (line.point_b.0, line.point_b.1)
                    {
                        return Err("invalid compiled jump edge or unresolved zone".into());
                    }
                    used_jump_zones.insert(usize::from(line.jump_zone_index));
                }
            }
            if geometry.jump_zones.len() > 65536
                || geometry.jump_zones.iter().enumerate().any(|(index, zone)| {
                    zone.polygon.points.len() < 3
                        || !motion_states.contains_key(&(zone.sector, zone.layer))
                        || lift_refs.contains(&zone.sector)
                        || !used_jump_zones.contains(&index)
                })
            {
                return Err("invalid compiled jump zone or unresolved motion area".into());
            }
            if !geometry.jump_zones.is_empty() {
                level.proto.grid_chunk_order.push(ProtoGridChunk::Jump);
                level.proto.jump_zones = geometry.jump_zones;
                level.proto.jump_line_pairs = geometry.jump_line_pairs;
            }
            if !geometry.movement_transitions.is_empty() {
                level.proto.grid_chunk_order.push(ProtoGridChunk::Patch);
                level
                    .proto
                    .element_chunk_order
                    .push(ProtoElementChunk::Patch);
                for transition in geometry.movement_transitions {
                    level.proto.patches.push(RawPatch {
                        element_fx: RawElementFx {
                            sprite: RawSpriteRef {
                                frame_profile_name: String::new(),
                                profile_name: String::new(),
                                position_x: transition.waypoint.0,
                                position_y: transition.waypoint.1,
                                elevation: 0,
                            },
                            blit_type: 0,
                            active: false,
                            force_display: false,
                            display_polyline: Vec::new(),
                        },
                        active: transition.active,
                        definitive: transition.definitive,
                        pathfinder_changing_obstacles: 0,
                        pathfinder_sector: None,
                        pathfinder_layer: None,
                        additional_motion_changes: transition.motion_changes,
                        start_animation_valid: false,
                        transition_animation_valid: false,
                        end_animation_valid: false,
                        waypoint: transition.waypoint,
                        sector: transition.sector,
                        layer: transition.layer,
                        final_layer: transition.layer,
                        integrate_in_background: false,
                        old_masks: transition
                            .initial_masks
                            .iter()
                            .map(|&index| mask_refs[usize::from(index)])
                            .collect(),
                        new_masks: transition
                            .applied_masks
                            .iter()
                            .map(|&index| mask_refs[usize::from(index)])
                            .collect(),
                        old_sight_obstacles: transition.initial_sight,
                        new_sight_obstacles: transition.applied_sight,
                        old_mouse_sector: SectorPolygon { points: Vec::new() },
                        new_mouse_sector: SectorPolygon { points: Vec::new() },
                        old_masking_sector: SectorPolygon { points: Vec::new() },
                        new_masking_sector: SectorPolygon { points: Vec::new() },
                        apply_sector: transition.apply_polygon,
                        no_apply_sector: transition.no_apply_polygon,
                        door_triggered: transition.door_links.as_ref().is_some_and(|links| {
                            links.mode == CompiledDoorLinkMode::TriggerTransition
                        }),
                        triggers_door: transition
                            .door_links
                            .as_ref()
                            .is_some_and(|links| links.mode == CompiledDoorLinkMode::SwapRights),
                        door_indices: transition
                            .door_links
                            .map_or_else(Vec::new, |links| links.indices),
                    });
                }
            }
            for sound in &geometry.sound_sources {
                let delay_valid = match (sound.source_kind, sound.delayed_params) {
                    (2, Some((min, max, step))) => min <= max && step < u16::MAX,
                    (2, None) => false,
                    (_, None) => true,
                    _ => false,
                };
                let spatial_valid = match (
                    sound.inner_distance,
                    sound.outer_distance,
                    sound.inner_volume,
                    sound.outer_volume,
                    sound.noise_covering_distance,
                    sound.polyline.as_ref(),
                ) {
                    (None, None, None, None, None, None) => sound.global,
                    (Some(inner), Some(outer), Some(iv), Some(ov), Some(_), Some(points)) => {
                        !sound.global
                            && inner <= outer
                            && iv <= 100
                            && ov <= 100
                            && !points.is_empty()
                    }
                    _ => false,
                };
                let breaks_valid =
                    sound
                        .polyline_breaks
                        .iter()
                        .enumerate()
                        .all(|(index, &point)| {
                            !sound.global
                                && point > 0
                                && sound
                                    .polyline
                                    .as_ref()
                                    .is_some_and(|points| (point as usize) < points.len())
                                && (index == 0 || sound.polyline_breaks[index - 1] < point)
                        });
                if sound.id < 0
                    || sound.source_kind > 3
                    || sound.altitude > 3
                    || !delay_valid
                    || !spatial_valid
                    || !breaks_valid
                {
                    return Err("invalid compiled environmental sound source".into());
                }
            }
            for animation in &geometry.animations {
                if animation.sprite.frame_profile_name.trim().is_empty()
                    || animation.sprite.profile_name.trim().is_empty()
                {
                    return Err(
                        "compiled scenery animation requires a sprite file and profile".into(),
                    );
                }
            }
            if !geometry.animations.is_empty() {
                level
                    .proto
                    .element_chunk_order
                    .push(ProtoElementChunk::Animation);
            }
            level.proto.animations = geometry.animations;
            level.proto.sound_sources = geometry.sound_sources;
            level.proto.lifts = geometry.lifts;
            if let Some(settings) = geometry.map_settings {
                if settings.default_material > 8 {
                    return Err("invalid compiled map default material".into());
                }
                level.proto.misc = Some(ProtoMisc {
                    control_crc: 0,
                    forest_level: settings.forest_level,
                    default_material: u32::from(settings.default_material),
                });
            }
            level.proto.material_sectors = geometry.material_sectors;
            level.proto.sight_material_indices = geometry.sight_material_indices;
            level.proto.motion_data = Some(geometry.motion_data);
            level.proto.sight_obstacles = geometry.sight_obstacles;
            level.proto.elevation_lines = geometry.elevation_lines;
            level.proto.masks = geometry.masks;
            level.proto.buildings = geometry.buildings;
            // Asset interiors currently describe empty rooms. The runtime needs
            // one explicit occupant record per room, including unoccupied ones.
            level.mission.building_tenants = level
                .proto
                .buildings
                .iter()
                .map(|_| RawBuildingTenants {
                    tenant_element_indices: Vec::new(),
                    arrow_reserve: false,
                })
                .collect();
            level
                .proto
                .buildings
                .push(RawBuildingEntry::StandaloneDoors {
                    doors: geometry.doors,
                });
        }
        Ok(level)
    }

    /// Produce an empty `LoadedLevel` for authored construction or isolated tests
    /// without reading game data.  All
    /// `Vec`/`Option` fields are empty; scalar fields are zero.
    ///
    /// The engine initialisation runs through every level-load phase
    /// (mission-stream spawn, motion data consume, init_ai) with
    /// nothing to process — the resulting engine has no entities,
    /// no pathfinder graph, no motion lines.  That's exactly what
    /// the previous generation of tests wanted from the old blank
    /// `Engine::new(EngineArgs { ..Default::default() })` path, so
    /// it slots in cleanly.
    pub fn empty() -> Self {
        Self {
            proto: LoadedProtoLevel {
                format: LevelFormat::Fullgame,
                misc: None,
                element_chunk_order: Vec::new(),
                grid_chunk_order: Vec::new(),
                patches: Vec::new(),
                animations: Vec::new(),
                material_sectors: Vec::new(),
                light_sectors: Vec::new(),
                elevation_lines: Vec::new(),
                masks: Vec::new(),
                sight_obstacles: Vec::new(),
                sight_material_indices: Vec::new(),
                sound_sources: Vec::new(),
                jump_zones: Vec::new(),
                jump_line_pairs: Vec::new(),
                lifts: Vec::new(),
                buildings: Vec::new(),
                motion_data: None,
            },
            mission: LoadedMission {
                format: LevelFormat::Fullgame,
                record_names: Default::default(),
                reserve_null_ai_handle: false,
                authored_spawn_roster: false,
                header: MissionHeader {
                    control_crc: 0,
                    ambiance: 0, // Day
                    map_filename: String::new(),
                    mission_profile_id: 0,
                },
                grid_chunk_order: Vec::new(),
                element_chunk_order: Vec::new(),
                element_group_order: Vec::new(),
                beam_mes: Vec::new(),
                soldiers: Vec::new(),
                civilians: Vec::new(),
                targets: Vec::new(),
                bonuses: Vec::new(),
                pcs_to_rescue: Vec::new(),
                scrolls: Vec::new(),
                mission_patches: Vec::new(),
                building_tenants: Vec::new(),
                script_objects: None,
                hiking_paths: Vec::new(),
                mobile_elements: Vec::new(),
                tactic_data: None,
                timed_mission: None,
                ambience_schedule: Vec::new(),
            },
            diplomacy: None,
        }
    }
}

// ═══════════════════════════════════════════════════════════════════
//  Public loading entry point
// ═══════════════════════════════════════════════════════════════════

const PROTO_EXTENSION: &str = ".rhp";
const MISSION_EXTENSION: &str = ".rhm";
const BEGGAR_SCROLL_SET_COUNT: usize = 10;

fn open_level_file(files: &crate::sbfile::SbFileSystem, path: &str) -> Result<SbFile, LevelError> {
    files.open(path).map_err(|code| {
        if code == crate::sbfile::SbFileError::NotFound {
            LevelError::FileNotFound(path.to_owned())
        } else {
            LevelError::Legacy(LegacyIoError {
                path: path.to_owned(),
                offset: 0,
                field: "open".to_owned(),
                kind: crate::legacy_io::LegacyIoErrorKind::SbFile(code),
            })
        }
    })
}

/// Load a complete level from proto-level (`.rhp`) and mission (`.rhm`) files.
///
/// `is_beggar` determines whether a given civilian profile index is a beggar.
/// Beggars have extra scroll-set data in the binary; without this predicate
/// the file cannot be parsed correctly.
pub fn load_level(
    mission_name: &str,
    proto_level_name: &str,
    level_directory: &str,
    is_beggar: &dyn Fn(u32) -> bool,
    progress: &mut dyn FnMut(f32),
) -> Result<LoadedLevel, LevelError> {
    load_level_with_files(
        mission_name,
        proto_level_name,
        level_directory,
        is_beggar,
        progress,
        &SbFile::snapshot_legacy_file_system(),
    )
}

/// Prepare a level using only the caller's file authority.
pub fn load_level_with_files(
    mission_name: &str,
    proto_level_name: &str,
    level_directory: &str,
    is_beggar: &dyn Fn(u32) -> bool,
    progress: &mut dyn FnMut(f32),
    files: &crate::sbfile::SbFileSystem,
) -> Result<LoadedLevel, LevelError> {
    let proto_path = format!(
        "{}/{}{}",
        level_directory, proto_level_name, PROTO_EXTENSION
    );
    let mission_path = format!("{}/{}{}", level_directory, mission_name, MISSION_EXTENSION);

    // Open proto-level and detect format
    let proto_file = open_level_file(files, &proto_path)?;
    let mut proto_reader = ChunkReader::new(proto_file);

    let format = {
        let tag = proto_reader.peek_next_chunk()?;
        LevelFormat::detect(&tag)?
    };

    tracing::info!(
        "Loading level: proto='{}', mission='{}', format={:?}",
        proto_level_name,
        mission_name,
        format
    );

    let proto = load_proto_level(&mut proto_reader, format)?;
    progress(1.0);

    // Open and load mission
    let mission_file = open_level_file(files, &mission_path)?;
    let mut mission_reader = ChunkReader::new(mission_file);

    let mission = load_mission(&mut mission_reader, format, is_beggar)?;
    progress(1.0);

    Ok(LoadedLevel {
        proto,
        mission,
        diplomacy: None,
    })
}

// ═══════════════════════════════════════════════════════════════════
//  Proto-level loading
// ═══════════════════════════════════════════════════════════════════

pub fn load_proto_level(
    reader: &mut ChunkReader,
    format: LevelFormat,
) -> Result<LoadedProtoLevel, LevelError> {
    reader.chunk_start(format.proto_tag(), format.file_version())?;

    let mut misc = None;
    let mut element_chunk_order = Vec::new();
    let mut grid_chunk_order = Vec::new();
    let mut patches = Vec::new();
    let mut animations = Vec::new();
    let mut material_sectors = Vec::new();
    let mut light_sectors = Vec::new();
    let mut elevation_lines = Vec::new();
    let mut masks = Vec::new();
    let mut sight_obstacles = Vec::new();
    let mut sight_material_indices = Vec::new();
    let mut sound_sources = Vec::new();
    let mut jump_zones = Vec::new();
    let mut jump_line_pairs = Vec::new();
    let mut lifts = Vec::new();
    let mut buildings = Vec::new();
    let mut motion_data = None;
    let mut skipped_chunks = Vec::new();

    while !reader.at_end_of_chunk() {
        let tag = reader.peek_next_chunk()?;

        if tag == *format.misc_tag() {
            tracing::debug!("Proto: loading MISC chunk");
            misc = Some(read_proto_misc(reader, format)?);
        } else if tag == *format.patch_tag() {
            tracing::debug!("Proto: loading PATCH chunk");
            element_chunk_order.push(ProtoElementChunk::Patch);
            grid_chunk_order.push(ProtoGridChunk::Patch);
            patches = read_proto_patches(reader, format, true)?;
        } else if tag == *format.animation_tag() {
            tracing::debug!("Proto: loading ANIMATION chunk");
            element_chunk_order.push(ProtoElementChunk::Animation);
            animations = read_proto_animations(reader, format)?;
        } else if tag == *format.material_tag() {
            tracing::debug!("Proto: loading MATERIAL chunk");
            grid_chunk_order.push(ProtoGridChunk::Material);
            material_sectors = read_material_sectors(reader, format)?;
        } else if tag == *format.light_tag() {
            tracing::debug!("Proto: loading LIGHT chunk");
            grid_chunk_order.push(ProtoGridChunk::Light);
            light_sectors = read_light_sectors(reader, format)?;
        } else if tag == *format.bond_tag() {
            tracing::debug!("Proto: loading BOND chunk");
            grid_chunk_order.push(ProtoGridChunk::Bond);
            elevation_lines = read_elevation_lines(reader, format)?;
        } else if tag == *format.mask_tag() {
            tracing::debug!("Proto: loading MASK chunk");
            masks = read_masks(reader, format)?;
        } else if tag == *format.sight_tag() {
            tracing::debug!("Proto: loading SIGHT chunk");
            grid_chunk_order.push(ProtoGridChunk::Sight);
            let sight = read_sight_obstacles(reader, format)?;
            sight_obstacles = sight.obstacles;
            sight_material_indices = sight.material_indices;
        } else if tag == *format.sound_tag() {
            tracing::debug!("Proto: loading SOUND chunk");
            sound_sources = read_sound_sources(reader, format)?;
        } else if tag == *format.jump_tag() {
            tracing::debug!("Proto: loading JUMP chunk");
            grid_chunk_order.push(ProtoGridChunk::Jump);
            (jump_zones, jump_line_pairs) = read_jump_stuff(reader, format)?;
        } else if tag == *format.lift_tag() {
            tracing::debug!("Proto: loading LIFT chunk");
            grid_chunk_order.push(ProtoGridChunk::Lift);
            lifts = read_lifts(reader, format)?;
        } else if tag == *format.building_tag() {
            tracing::debug!("Proto: loading BUILDING chunk");
            grid_chunk_order.push(ProtoGridChunk::Building);
            buildings = read_buildings(reader, format)?;
        } else if tag == *format.motion_tag() {
            tracing::debug!("Proto: loading MOTION chunk");
            grid_chunk_order.push(ProtoGridChunk::Motion);
            motion_data = Some(read_motion_data(reader, format)?);
        } else if tag == *format.background_tag() {
            // "There is no background in proto-levels!" — proto-level streams
            // never carry a background chunk, so this is unexpected.
            tracing::warn!("Proto: unexpected BACKGROUND chunk, skipping");
            reader.skip_chunk()?;
            skipped_chunks.push(tag_str(&tag));
        } else {
            let name = tag_str(&tag);
            tracing::warn!("Proto: skipping unknown chunk '{}'", name);
            reader.skip_chunk()?;
            skipped_chunks.push(name);
        }
    }

    reader.chunk_end()?;

    tracing::info!(
        "Proto loaded: misc={}, {} patches, {} animations, {} materials, \
         {} lights, {} bonds, {} masks, {} sights, {} sounds, \
         {} jump_zones, {} jump_pairs, {} lifts, {} buildings, motion={}, {} skipped",
        misc.is_some(),
        patches.len(),
        animations.len(),
        material_sectors.len(),
        light_sectors.len(),
        elevation_lines.len(),
        masks.len(),
        sight_obstacles.len(),
        sound_sources.len(),
        jump_zones.len(),
        jump_line_pairs.len(),
        lifts.len(),
        buildings.len(),
        motion_data.is_some(),
        skipped_chunks.len(),
    );

    Ok(LoadedProtoLevel {
        format,
        misc,
        element_chunk_order,
        grid_chunk_order,
        patches,
        animations,
        material_sectors,
        light_sectors,
        elevation_lines,
        masks,
        sight_obstacles,
        sight_material_indices,
        sound_sources,
        jump_zones,
        jump_line_pairs,
        lifts,
        buildings,
        motion_data,
    })
}

// ── Shared sub-readers ─────────────────────────────────────────────

/// Read a sector polygon.
///
/// Binary format:
/// - \[fullgame: u8 padding\]
/// - u16 point count
/// - per point: i16 x, i16 y
/// - \[fullgame: u8 padding\]
fn read_sector_polygon(
    reader: &mut ChunkReader,
    format: LevelFormat,
) -> Result<SectorPolygon, LevelError> {
    reader.read_padding_if_fullgame(format)?;

    let num_points = reader.read_u16()?;
    let mut points = Vec::with_capacity(num_points as usize);
    for _ in 0..num_points {
        let x = reader.read_i16()?;
        let y = reader.read_i16()?;
        points.push((x, y));
    }

    reader.read_padding_if_fullgame(format)?;

    Ok(SectorPolygon { points })
}

/// Read the MOTION chunk (motion obstacles + pathfinder graph bytes).
///
/// We read the motion obstacles into raw structs and capture the remaining
/// bytes as the graph data (parsed later by `PathGraph::load_from_proto_stream`).
fn read_motion_data(
    reader: &mut ChunkReader,
    format: LevelFormat,
) -> Result<RawMotionData, LevelError> {
    reader.chunk_start(format.motion_tag(), format.motion_ver())?;

    // ── Part 1: Motion obstacles ──
    let num_layers = reader.read_u16()?;
    let mut layers = Vec::with_capacity(num_layers as usize);

    for _layer_idx in 0..num_layers {
        let num_areas = reader.read_u16()?;
        let mut areas = Vec::with_capacity(num_areas as usize);

        for _area_idx in 0..num_areas {
            let is_lift = reader.read_bool()?;
            let state_id = reader.read_u32()?;

            // Sector polygon
            let polygon = read_sector_polygon(reader, format)?;

            // Skeleton segments
            let num_segments = reader.read_u16()?;
            let mut skeleton_segments = Vec::with_capacity(num_segments as usize);
            for _ in 0..num_segments {
                let x1 = reader.read_i16()?;
                let y1 = reader.read_i16()?;
                let x2 = reader.read_i16()?;
                let y2 = reader.read_i16()?;
                skeleton_segments.push(((x1, y1), (x2, y2)));
            }

            // Flags (crouched)
            let flags = reader.read_u32()?;

            // Motion obstacles (sub-sectors within this area)
            let num_obstacles = reader.read_u16()?;
            let mut obstacles = Vec::with_capacity(num_obstacles as usize);
            for _ in 0..num_obstacles {
                let obs_state_id = reader.read_u32()?;
                let obs_polygon = read_sector_polygon(reader, format)?;
                obstacles.push(RawMotionObstacle {
                    precise_polygon: Vec::new(),
                    state_id: obs_state_id,
                    polygon: obs_polygon,
                });
            }

            areas.push(RawMotionArea {
                precise_polygon: Vec::new(),
                is_lift,
                state_id,
                polygon,
                skeleton_segments,
                flags,
                obstacles,
            });
        }

        layers.push(areas);
    }

    // ── Part 2: Pathfinder graph ──
    // The remaining bytes in this chunk are the graph data,
    // parsed later by PathGraph::load_from_proto_stream.
    let graph_remaining = reader.remaining_in_chunk();
    let graph_bytes = reader.read_bytes(graph_remaining)?;

    reader.chunk_end()?;

    tracing::info!(
        "MOTION chunk: {} layers, graph bytes: {}",
        layers.len(),
        graph_bytes.len(),
    );

    Ok(RawMotionData {
        legacy_navigation: true,
        layers,
        graph_bytes,
    })
}

/// Read a sprite reference for
/// `RHFRAMEKIND_ANIMATION`.
///
/// Binary format:
/// - Frame metadata: string (frame_profile_name), string (profile_name).
///   For ANIMATION kind, no alternate profile is read.
/// - Position metadata: i16 x, i16 y, u16 elevation.
fn read_sprite_ref_animation(reader: &mut ChunkReader) -> Result<RawSpriteRef, LevelError> {
    let frame_profile_name = reader.read_string()?;
    let profile_name = reader.read_string()?;
    let position_x = reader.read_i16()?;
    let position_y = reader.read_i16()?;
    let elevation = reader.read_u16()?;

    Ok(RawSpriteRef {
        frame_profile_name,
        profile_name,
        position_x,
        position_y,
        elevation,
    })
}

/// Read an effect element.
///
/// Binary format:
/// 1. Sprite ref (ANIMATION kind)
/// 2. u8 blit_type
/// 3. bool active
/// 4. bool force_display
/// 5. \[fullgame: u8 padding\]
/// 6. u16 point_count + (i16, i16) pairs
/// 7. \[fullgame: u8 padding\]
fn read_element_fx(
    reader: &mut ChunkReader,
    format: LevelFormat,
) -> Result<RawElementFx, LevelError> {
    let sprite = read_sprite_ref_animation(reader)?;
    let blit_type = reader.read_u8()?;
    let active = reader.read_bool()?;
    let force_display = reader.read_bool()?;

    reader.read_padding_if_fullgame(format)?;

    let num_points = reader.read_u16()?;
    let mut display_polyline = Vec::with_capacity(num_points as usize);
    for _ in 0..num_points {
        let x = reader.read_i16()?;
        let y = reader.read_i16()?;
        display_polyline.push((x, y));
    }

    reader.read_padding_if_fullgame(format)?;

    Ok(RawElementFx {
        sprite,
        blit_type,
        active,
        force_display,
        display_polyline,
    })
}

// ── CHUNK_MISC reader ──────────────────────────────────────────────

fn read_proto_misc(reader: &mut ChunkReader, format: LevelFormat) -> Result<ProtoMisc, LevelError> {
    reader.chunk_start(format.misc_tag(), format.misc_ver())?;

    let control_crc = reader.read_u32()?;
    let forest_level = reader.read_bool()?;
    let default_material = reader.read_u32()?;

    reader.chunk_end()?;

    tracing::info!(
        "MISC: crc={:#x}, forest={}, material={}",
        control_crc,
        forest_level,
        default_material,
    );

    Ok(ProtoMisc {
        control_crc,
        forest_level,
        default_material,
    })
}

// ── CHUNK_PATCH reader ─────────────────────────────────────────────

/// Read patches from the prototype stream.
///
/// `is_proto_level` controls which chunk tag is expected:
/// - proto-level: CHUNK_PATCH
/// - mission: CHUNK_PATCH_2 (fullgame) or CHUNK_PATCH (demo)
fn read_proto_patches(
    reader: &mut ChunkReader,
    format: LevelFormat,
    is_proto_level: bool,
) -> Result<Vec<RawPatch>, LevelError> {
    let tag = if is_proto_level {
        format.patch_tag()
    } else {
        format.patch2_tag()
    };
    reader.chunk_start(tag, format.patch_ver())?;

    let num_patches = reader.read_u16()?;
    let mut patches = Vec::with_capacity(num_patches as usize);

    for i in 0..num_patches {
        let patch = read_one_patch(reader, format)?;
        tracing::trace!(
            "  patch {}: sprite='{}'",
            i,
            patch.element_fx.sprite.frame_profile_name
        );
        patches.push(patch);
    }

    reader.chunk_end()?;
    Ok(patches)
}

/// Read a single patch from the prototype stream.
fn read_one_patch(reader: &mut ChunkReader, format: LevelFormat) -> Result<RawPatch, LevelError> {
    // 1. ElementFX (sprite + display polygon)
    let element_fx = read_element_fx(reader, format)?;

    // 2. Activity
    let active = reader.read_bool()?;

    // 3. Pathfinder changing obstacles
    let raw_pf = reader.read_u32()?;
    let (pathfinder_changing_obstacles, pathfinder_sector, pathfinder_layer) = if raw_pf != 0 {
        let sector = reader.read_u16()?;
        let layer = reader.read_u16()?;
        // The stored value is encoded as `(real - 1) >> 1`; decode the inverse.
        ((raw_pf - 1) >> 1, Some(sector), Some(layer))
    } else {
        (0, None, None)
    };

    // 4. Animation validity flags
    let start_animation_valid = reader.read_bool()?;
    let transition_animation_valid = reader.read_bool()?;
    let end_animation_valid = reader.read_bool()?;

    // 5. Waypoint
    let way_x = reader.read_i16()?;
    let way_y = reader.read_i16()?;

    // 6. Sector & layer
    let sector = reader.read_u16()?;
    let layer = reader.read_u16()?;

    // 7. Definitive (inverted!)
    let definitive = !reader.read_bool()?;

    // 8. Integrate in background
    let integrate_in_background = reader.read_bool()?;

    // 9. Old masks
    let num_old_masks = reader.read_u16()?;
    let mut old_masks = Vec::with_capacity(num_old_masks as usize);
    for _ in 0..num_old_masks {
        let mask_layer = reader.read_u16()?;
        let mask_index = reader.read_u16()?;
        old_masks.push(MaskRef {
            layer: mask_layer,
            index: mask_index,
        });
    }

    // 10. Old sight obstacles
    let num_old_sight = reader.read_u16()?;
    let mut old_sight_obstacles = Vec::with_capacity(num_old_sight as usize);
    for _ in 0..num_old_sight {
        old_sight_obstacles.push(reader.read_u16()?);
    }

    // 11. Old clickable sector
    let old_mouse_sector = read_sector_polygon(reader, format)?;
    // 12. Old masking mouse sector
    let old_masking_sector = read_sector_polygon(reader, format)?;

    // 13. New masks
    let num_new_masks = reader.read_u16()?;
    let mut new_masks = Vec::with_capacity(num_new_masks as usize);
    for _ in 0..num_new_masks {
        let mask_layer = reader.read_u16()?;
        let mask_index = reader.read_u16()?;
        new_masks.push(MaskRef {
            layer: mask_layer,
            index: mask_index,
        });
    }

    // 14. New sight obstacles
    let num_new_sight = reader.read_u16()?;
    let mut new_sight_obstacles = Vec::with_capacity(num_new_sight as usize);
    for _ in 0..num_new_sight {
        new_sight_obstacles.push(reader.read_u16()?);
    }

    // 15. New clickable sector
    let new_mouse_sector = read_sector_polygon(reader, format)?;
    // 16. New masking mouse sector
    let new_masking_sector = read_sector_polygon(reader, format)?;

    // 17. Apply sector
    let apply_sector = read_sector_polygon(reader, format)?;
    // 18. No-apply sector
    let no_apply_sector = read_sector_polygon(reader, format)?;

    // 19. Door data
    let door_triggered = reader.read_bool()?;
    let triggers_door = reader.read_bool()?;

    let num_doors = reader.read_u16()?;
    let mut door_indices = Vec::with_capacity(num_doors as usize);
    for _ in 0..num_doors {
        door_indices.push(reader.read_u16()?);
    }

    // 20. Final layer
    let final_layer = reader.read_u16()?;

    Ok(RawPatch {
        element_fx,
        active,
        pathfinder_changing_obstacles,
        pathfinder_sector,
        pathfinder_layer,
        additional_motion_changes: Vec::new(),
        start_animation_valid,
        transition_animation_valid,
        end_animation_valid,
        waypoint: (way_x, way_y),
        sector,
        layer,
        definitive,
        integrate_in_background,
        old_masks,
        old_sight_obstacles,
        old_mouse_sector,
        old_masking_sector,
        new_masks,
        new_sight_obstacles,
        new_mouse_sector,
        new_masking_sector,
        apply_sector,
        no_apply_sector,
        door_triggered,
        triggers_door,
        door_indices,
        final_layer,
    })
}

// ── CHUNK_ANIMATION reader ─────────────────────────────────────────

fn read_proto_animations(
    reader: &mut ChunkReader,
    format: LevelFormat,
) -> Result<Vec<RawElementFx>, LevelError> {
    reader.chunk_start(format.animation_tag(), format.animation_ver())?;

    let num_animations = reader.read_u16()?;
    let mut animations = Vec::with_capacity(num_animations as usize);

    for i in 0..num_animations {
        let fx = read_element_fx(reader, format)?;
        tracing::trace!(
            "  animation {}: sprite='{}'",
            i,
            fx.sprite.frame_profile_name
        );
        animations.push(fx);
    }

    reader.chunk_end()?;
    Ok(animations)
}

// ═══════════════════════════════════════════════════════════════════
//  Mission loading
// ═══════════════════════════════════════════════════════════════════

pub fn load_mission(
    reader: &mut ChunkReader,
    format: LevelFormat,
    is_beggar: &dyn Fn(u32) -> bool,
) -> Result<LoadedMission, LevelError> {
    reader.chunk_start(format.mission_tag(), format.file_version())?;

    // Header must be the first chunk
    let header = read_header(reader, format)?;

    tracing::info!(
        "Mission header: ambiance={}, map='{}', profile_id={}",
        header.ambiance,
        header.map_filename,
        header.mission_profile_id
    );

    let mut beam_mes = Vec::new();
    let mut grid_chunk_order = Vec::new();
    let mut element_chunk_order = Vec::new();
    let mut element_group_order = Vec::new();
    let mut soldiers = Vec::new();
    let mut civilians = Vec::new();
    let mut targets = Vec::new();
    let mut bonuses = Vec::new();
    let mut pcs_to_rescue = Vec::new();
    let mut scrolls = Vec::new();
    let mut mission_patches = Vec::new();
    let mut building_tenants = Vec::new();
    let mut script_objects = None;
    let mut hiking_paths = Vec::new();
    let mut mobile_elements = Vec::new();
    let mut tactic_data = None;
    let mut skipped_chunks = Vec::new();

    while !reader.at_end_of_chunk() {
        let tag = reader.peek_next_chunk()?;
        if tag == *format.element_tag() {
            element_chunk_order.push(MissionElementChunk::Element);
            let elems = read_elements(reader, format, is_beggar)?;
            element_group_order = elems.group_order;
            beam_mes = elems.beam_mes;
            soldiers = elems.soldiers;
            civilians = elems.civilians;
            targets = elems.targets;
            pcs_to_rescue = elems.pcs_to_rescue;
        } else if tag == *format.bonus_tag() {
            element_chunk_order.push(MissionElementChunk::Bonus);
            bonuses = read_bonuses(reader, format)?;
        } else if tag == *format.scroll_tag() {
            element_chunk_order.push(MissionElementChunk::Scroll);
            scrolls = read_scrolls(reader, format)?;
        } else if tag == *format.patch2_tag() || tag == *format.patch_tag() {
            tracing::debug!("Mission: loading PATCH_2 chunk");
            grid_chunk_order.push(MissionGridChunk::Patch);
            element_chunk_order.push(MissionElementChunk::Patch);
            mission_patches = read_proto_patches(reader, format, false)?;
        } else if tag == *format.tenant_tag() {
            tracing::debug!("Mission: loading TENANT chunk");
            building_tenants = read_building_tenants(reader, format)?;
        } else if tag == *format.mobile_tag() {
            tracing::debug!("Mission: loading MOBILE chunk");
            element_chunk_order.push(MissionElementChunk::Mobile);
            mobile_elements = read_mobile_elements(reader, format)?;
        } else if tag == *format.script_tag() {
            tracing::debug!("Mission: loading SCRIPT chunk");
            grid_chunk_order.push(MissionGridChunk::Script);
            script_objects = Some(read_script_objects(reader, format)?);
        } else if tag == *format.path_tag() {
            tracing::debug!("Mission: loading PATH chunk");
            hiking_paths = read_hiking_paths(reader, format)?;
        } else if tag == *format.tactic_tag() {
            tracing::debug!("Mission: loading TACTIC chunk");
            grid_chunk_order.push(MissionGridChunk::Tactic);
            tactic_data = Some(read_tactic_data(reader, format)?);
        } else {
            let name = tag_str(&tag);
            // All mission chunks now handled
            tracing::warn!("Mission: skipping chunk '{}'", name);
            reader.skip_chunk()?;
            skipped_chunks.push(name);
        }
    }

    reader.chunk_end()?;

    tracing::info!(
        "Mission loaded: {} soldiers, {} civilians, {} targets, \
         {} bonuses, {} beam-mes, {} PCs, {} scrolls, {} patches, {} tenants, \
         script_objects={}, {} paths, {} mobiles, tactic={}, {} skipped",
        soldiers.len(),
        civilians.len(),
        targets.len(),
        bonuses.len(),
        beam_mes.len(),
        pcs_to_rescue.len(),
        scrolls.len(),
        mission_patches.len(),
        building_tenants.len(),
        script_objects
            .as_ref()
            .map(|so| so.points.len() + so.sectors.len())
            .unwrap_or(0),
        hiking_paths.len(),
        mobile_elements.len(),
        tactic_data.is_some(),
        skipped_chunks.len()
    );

    Ok(LoadedMission {
        format,
        record_names: std::mem::take(&mut reader.record_names),
        reserve_null_ai_handle: false,
        authored_spawn_roster: false,
        header,
        grid_chunk_order,
        element_chunk_order,
        element_group_order,
        beam_mes,
        soldiers,
        civilians,
        targets,
        bonuses,
        pcs_to_rescue,
        scrolls,
        mission_patches,
        building_tenants,
        script_objects,
        hiking_paths,
        mobile_elements,
        tactic_data,
        timed_mission: None,
        ambience_schedule: Vec::new(),
    })
}

// ── Header chunk ────────────────────────────────────────────────

fn read_header(reader: &mut ChunkReader, format: LevelFormat) -> Result<MissionHeader, LevelError> {
    reader.chunk_start(format.header_tag(), format.header_ver())?;

    let control_crc = reader.read_u32()?;
    let ambiance = reader.read_u32()?;
    let map_filename = reader.read_string()?;
    let mission_profile_id = reader.read_u32()?;

    reader.chunk_end()?;

    Ok(MissionHeader {
        control_crc,
        ambiance,
        map_filename,
        mission_profile_id,
    })
}

// ── Element chunk (actor groups) ────────────────────────────────

/// Collected entity data from the ELEMENT chunk.
struct ParsedElements {
    group_order: Vec<MissionElementGroup>,
    beam_mes: Vec<BeamMe>,
    soldiers: Vec<RawSoldier>,
    civilians: Vec<RawCivilian>,
    targets: Vec<RawTarget>,
    pcs_to_rescue: Vec<RawPcRescue>,
}

fn read_elements(
    reader: &mut ChunkReader,
    format: LevelFormat,
    is_beggar: &dyn Fn(u32) -> bool,
) -> Result<ParsedElements, LevelError> {
    let mut beam_mes = Vec::new();
    let mut soldiers = Vec::new();
    let mut civilians = Vec::new();
    let mut targets = Vec::new();
    let mut pcs_to_rescue = Vec::new();
    let mut group_order = Vec::new();
    reader.chunk_start(format.element_tag(), format.element_ver())?;

    let num_groups = reader.read_u16()?;

    for _ in 0..num_groups {
        let tag = reader.peek_next_chunk()?;
        if tag == *format.civilian_tag() {
            group_order.push(MissionElementGroup::Civilian);
            civilians = read_civilians(reader, format, is_beggar)?;
        } else if tag == *format.soldier_tag() {
            group_order.push(MissionElementGroup::Soldier);
            soldiers = read_soldiers(reader, format)?;
        } else if tag == *format.beamme_tag() {
            group_order.push(MissionElementGroup::BeamMe);
            beam_mes = read_beam_mes(reader, format)?;
        } else if tag == *format.target_tag() {
            group_order.push(MissionElementGroup::Target);
            targets = read_targets(reader, format)?;
        } else if tag == *format.pc_tag() {
            group_order.push(MissionElementGroup::PcToRescue);
            pcs_to_rescue = read_pcs_to_rescue(reader, format)?;
        } else if tag == *format.animal_tag() {
            group_order.push(MissionElementGroup::Animal);
            read_animals(reader, format)?;
        } else {
            return Err(LevelError::UnknownElementChunk(tag_str(&tag)));
        }
    }

    reader.chunk_end()?;
    Ok(ParsedElements {
        group_order,
        beam_mes,
        soldiers,
        civilians,
        targets,
        pcs_to_rescue,
    })
}

// ── Civilians ──────────────────────────────────────────────────

fn read_civilians(
    reader: &mut ChunkReader,
    format: LevelFormat,
    is_beggar: &dyn Fn(u32) -> bool,
) -> Result<Vec<RawCivilian>, LevelError> {
    let named = reader.named_chunk_start(format, format.civilian_tag(), format.civilian_ver())?;

    let count = reader.read_u16()?;
    let mut civilians = Vec::with_capacity(count as usize);

    for _ in 0..count {
        reader.read_record_name(named, "civilians")?;
        let position_x = reader.read_u16()?;
        let position_y = reader.read_u16()?;
        let direction = reader.read_u32()?;
        let action = reader.read_u32()?;
        let obstacle_index = reader.read_u16()?;
        let sector = reader.read_u16()?;
        let layer = reader.read_u16()?;
        let material = reader.read_u32()?;
        let profile_number = reader.read_u32()?;
        let path_id = reader.read_u16()?;
        let money = reader.read_u32()?;

        // Beggars have extra scroll-set data
        let beggar_scroll_sets = if is_beggar(profile_number) {
            let mut sets = Vec::with_capacity(BEGGAR_SCROLL_SET_COUNT);
            for _ in 0..BEGGAR_SCROLL_SET_COUNT {
                let scroll_count = reader.read_u16()?;
                let mut ids = Vec::with_capacity(scroll_count as usize);
                for _ in 0..scroll_count {
                    ids.push(reader.read_u16()?);
                }
                sets.push(ids);
            }
            Some(sets)
        } else {
            None
        };

        // Script binding.
        let script_class = if reader.read_bool()? {
            Some(reader.read_string()?)
        } else {
            None
        };

        civilians.push(RawCivilian {
            position_x,
            position_y,
            direction,
            action,
            obstacle_index,
            sector,
            layer,
            material,
            profile_number,
            allegiance: None,
            path_id,
            money,
            beggar_scroll_sets,
            script_class,
        });
    }

    reader.chunk_end()?;
    Ok(civilians)
}

fn read_animals(reader: &mut ChunkReader, format: LevelFormat) -> Result<(), LevelError> {
    // Shipped missions only require the empty BETE/MEOW header.
    reader.chunk_start(format.animal_tag(), format.animal_ver())?;
    let count = reader.read_u16()?;
    if count != 0 {
        return Err(LevelError::UnsupportedAnimalChunk(count));
    }
    reader.chunk_end()?;
    Ok(())
}

// ── Soldiers ──────────────────────────────────────────────────

fn read_soldiers(
    reader: &mut ChunkReader,
    format: LevelFormat,
) -> Result<Vec<RawSoldier>, LevelError> {
    let named = reader.named_chunk_start(format, format.soldier_tag(), format.soldier_ver())?;

    let count = reader.read_u16()?;
    let mut soldiers = Vec::with_capacity(count as usize);

    for _ in 0..count {
        reader.read_record_name(named, "soldiers")?;
        let position_x = reader.read_u16()?;
        let position_y = reader.read_u16()?;
        let direction = reader.read_u32()?;
        let action = reader.read_u32()?;
        let obstacle_index = reader.read_u16()?;
        let sector = reader.read_u16()?;
        let layer = reader.read_u16()?;
        let material = reader.read_u32()?;
        let profile_number = reader.read_u32()?;
        let tower_guard = reader.read_bool()?;
        let company_number = reader.read_u32()?;
        let drunk_level = reader.read_u32()?;
        let money = reader.read_u32()?;

        let num_subordinates = reader.read_u16()?;
        let mut subordinate_ids = Vec::with_capacity(num_subordinates as usize);
        for _ in 0..num_subordinates {
            subordinate_ids.push(reader.read_u16()?);
        }

        let path_id = reader.read_u16()?;
        let alert_path_id = reader.read_u16()?;

        // Script binding.
        let script_class = if reader.read_bool()? {
            Some(reader.read_string()?)
        } else {
            None
        };

        soldiers.push(RawSoldier {
            position_x,
            position_y,
            direction,
            action,
            obstacle_index,
            sector,
            layer,
            material,
            profile_number,
            profile_id: None,
            allegiance: None,
            command_interface: CommandInterface::None,
            mission_role: MissionRole::Combatant,
            combat_stance: CombatStance::Aggressive,
            revealed: false,
            tower_guard,
            company_number,
            drunk_level,
            money,
            subordinate_ids,
            path_id,
            alert_path_id,
            script_class,
        });
    }

    reader.chunk_end()?;
    Ok(soldiers)
}

// ── Beam-me points ─────────────────────────────────────────────

fn read_beam_mes(reader: &mut ChunkReader, format: LevelFormat) -> Result<Vec<BeamMe>, LevelError> {
    let named = reader.named_chunk_start(format, format.beamme_tag(), format.beamme_ver())?;

    let count = reader.read_u16()?;
    let mut beam_mes = Vec::with_capacity(count as usize);

    for index in 0..count {
        reader.read_record_name(named, "spawns")?;
        let pos_x = reader.read_i16()?;
        let pos_y = reader.read_i16()?;
        let direction = reader.read_u32()?;
        let action = reader.read_u32()?;
        let projection_area = reader.read_u16()?;
        let sector = reader.read_u16()?;
        let layer = reader.read_u16()?;
        let material = reader.read_u32()?;

        // 10 action requirement flags (1 byte each)
        let action_required = BeamMeActions {
            climb: reader.read_bool()?,
            jump: reader.read_bool()?,
            lockpick: reader.read_bool()?,
            archery: reader.read_bool()?,
            carry: reader.read_bool()?,
            tie: reader.read_bool()?,
            stun: reader.read_bool()?,
            lever: reader.read_bool()?,
            eat: reader.read_bool()?,
            search: reader.read_bool()?,
        };

        let scripted = reader.read_bool()?;
        let script = if scripted {
            Some(reader.read_string()?)
        } else {
            None
        };

        let required_pc = reader.read_u8()?;

        beam_mes.push(BeamMe {
            position: MapPoint::new(pos_x as f32, pos_y as f32),
            direction,
            action,
            projection_area,
            sector,
            layer,
            material,
            action_required,
            index,
            script,
            required_pc,
            profile_override: None,
            robin_role: false,
        });
    }

    reader.chunk_end()?;
    Ok(beam_mes)
}

// ── Beam-me summary scan (used by ProfileManager::import_beam_mes) ──

/// Result of a lightweight scan of a mission file for beam-me data only.
///
/// Extracts the per-mission beam-me count and the action-flag bundle from
/// every beam-me spawn point.  The full level loader does the same
/// parse, but this scan runs at profile-load time (before any level is
/// actually played) so the briefing UI and gang-selection math have
/// access to mission-wide required-action info.
#[derive(Debug, Clone, Default)]
pub struct MissionBeamMeScan {
    /// Beam-me count from the BEAMME chunk.  When multiple BEAMME chunks
    /// appear, the last one wins — in practice each ELEMENT chunk has at
    /// most one BEAMME group.
    pub number_of_beam_mes: u16,
    /// Action requirement flags per beam-me, in file order.  Callers can
    /// fan out one action requirement per `true` flag per beam-me; the
    /// per-beam-me grouping is preserved.
    pub action_flags: Vec<BeamMeActions>,
}

/// Scan a mission file for beam-me data only, skipping every other
/// chunk.  Used by `ProfileManager::import_beam_mes` to populate the
/// `number_of_beam_mes` / `required_actions` fields on each
/// `MissionProfile` after the CPF/JSON profile load.
///
/// On version mismatch in the BEAMME or ELEMENT chunk, returns the
/// `ChunkVersionMismatch` error — the caller should fall back to
/// `number_of_beam_mes = 5`.
pub fn scan_mission_for_beam_mes(path: &str) -> Result<MissionBeamMeScan, LevelError> {
    scan_mission_for_beam_mes_with_files(path, &SbFile::snapshot_legacy_file_system())
}

pub fn scan_mission_for_beam_mes_with_files(
    path: &str,
    files: &crate::sbfile::SbFileSystem,
) -> Result<MissionBeamMeScan, LevelError> {
    let file = open_level_file(files, path)?;
    let mut reader = ChunkReader::new(file);

    let format = {
        let tag = reader.peek_next_chunk()?;
        LevelFormat::detect(&tag)?
    };
    reader.chunk_start(format.mission_tag(), format.file_version())?;

    let mut scan = MissionBeamMeScan::default();

    while !reader.at_end_of_chunk() {
        let tag = reader.peek_next_chunk()?;
        if tag == *format.element_tag() {
            reader.chunk_start(format.element_tag(), format.element_ver())?;
            let num_groups = reader.read_u16()?;
            for _ in 0..num_groups {
                let inner = reader.peek_next_chunk()?;
                if inner == *format.beamme_tag() {
                    let beam_mes = read_beam_mes(&mut reader, format)?;
                    scan.number_of_beam_mes = beam_mes.len() as u16;
                    for bm in beam_mes {
                        scan.action_flags.push(bm.action_required);
                    }
                } else {
                    reader.skip_chunk()?;
                }
            }
            reader.chunk_end()?;
        } else {
            reader.skip_chunk()?;
        }
    }

    reader.chunk_end()?;
    Ok(scan)
}

// ── Targets ───────────────────────────────────────────────────

fn read_targets(
    reader: &mut ChunkReader,
    format: LevelFormat,
) -> Result<Vec<RawTarget>, LevelError> {
    let named = reader.named_chunk_start(format, format.target_tag(), format.target_ver())?;

    let count = reader.read_u16()?;
    let mut targets = Vec::with_capacity(count as usize);

    for _ in 0..count {
        reader.read_record_name(named, "targets")?;
        let position_x = reader.read_i16()?;
        let position_y = reader.read_i16()?;
        let position_z = reader.read_i16()?;
        let direction = reader.read_u32()?;
        let action = reader.read_u32()?;
        let obstacle_index = reader.read_u16()?;
        let sector = reader.read_u16()?;
        let layer = reader.read_u16()?;

        let filename = reader.read_string()?;
        let profile_name = reader.read_string()?;

        let action_filter = reader.read_u32()?;

        let action_position_x = reader.read_i16()?;
        let action_position_y = reader.read_i16()?;
        let action_sector = reader.read_u16()?;
        let action_layer = reader.read_u16()?;

        // Fullgame has an extra padding byte before the polyline
        if format.is_fullgame() {
            let _ = reader.read_u8()?;
        }

        let polyline_count = reader.read_u16()?;
        let mut polyline = Vec::with_capacity(polyline_count as usize);
        for _ in 0..polyline_count {
            let x = reader.read_i16()?;
            let y = reader.read_i16()?;
            polyline.push((x, y));
        }

        // Fullgame has an extra padding byte after the polyline
        if format.is_fullgame() {
            let _ = reader.read_u8()?;
        }

        let blit_type = reader.read_u8()?;

        // Script data loaded from the stream
        let has_script = reader.read_bool()?;
        let script_class = if has_script {
            Some(reader.read_string()?)
        } else {
            None
        };

        targets.push(RawTarget {
            position_x,
            position_y,
            position_z,
            direction,
            action,
            obstacle_index,
            sector,
            layer,
            filename,
            profile_name,
            action_filter,
            action_position_x,
            action_position_y,
            action_sector,
            action_layer,
            polyline,
            blit_type,
            script_class,
            character_sprite: false,
        });
    }

    reader.chunk_end()?;
    Ok(targets)
}

// ── PCs to rescue ──────────────────────────────────────────────

fn read_pcs_to_rescue(
    reader: &mut ChunkReader,
    format: LevelFormat,
) -> Result<Vec<RawPcRescue>, LevelError> {
    let named = reader.named_chunk_start(format, format.pc_tag(), format.pc_ver())?;

    let count = reader.read_u16()?;
    let mut pcs = Vec::with_capacity(count as usize);

    for _ in 0..count {
        reader.read_record_name(named, "heroes")?;
        let position_x = reader.read_i16()?;
        let position_y = reader.read_i16()?;
        let direction = reader.read_u32()?;
        let action = reader.read_u32()?;
        let obstacle_index = reader.read_u16()?;
        let sector = reader.read_u16()?;
        let layer = reader.read_u16()?;
        let material = reader.read_u32()?;
        let profile_index = reader.read_u32()?;
        let attributes = reader.read_u32()?;

        // Script data loaded from the stream
        let has_script = reader.read_bool()?;
        let script_class = if has_script {
            Some(reader.read_string()?)
        } else {
            None
        };

        pcs.push(RawPcRescue {
            position_x,
            position_y,
            direction,
            action,
            obstacle_index,
            sector,
            layer,
            material,
            profile_index,
            allegiance: None,
            decision_policy: DecisionPolicy::Scripted,
            command_interface: CommandInterface::None,
            mission_role: MissionRole::RescueTarget,
            combat_stance: CombatStance::Defensive,
            ai_profile: None,
            playable: false,
            attributes,
            script_class,
        });
    }

    reader.chunk_end()?;
    Ok(pcs)
}

// ── Bonuses ───────────────────────────────────────────────────

fn read_bonuses(
    reader: &mut ChunkReader,
    format: LevelFormat,
) -> Result<Vec<RawBonus>, LevelError> {
    let named = reader.named_chunk_start(format, format.bonus_tag(), format.bonus_ver())?;

    let count = reader.read_u16()?;
    let mut bonuses = Vec::with_capacity(count as usize);

    for _ in 0..count {
        reader.read_record_name(named, "items")?;
        let bonus_type = reader.read_u16()?;
        let quantity = reader.read_u16()?;
        let position_x = reader.read_u16()?;
        let position_y = reader.read_u16()?;
        let direction = reader.read_u32()?;
        let action = reader.read_u32()?;
        let obstacle_index = reader.read_u16()?;
        let sector = reader.read_u16()?;
        let layer = reader.read_u16()?;

        bonuses.push(RawBonus {
            bonus_type,
            quantity,
            position_x,
            position_y,
            direction,
            action,
            obstacle_index,
            sector,
            layer,
        });
    }

    reader.chunk_end()?;
    Ok(bonuses)
}

// ── Scrolls ───────────────────────────────────────────────────

fn read_scrolls(
    reader: &mut ChunkReader,
    format: LevelFormat,
) -> Result<Vec<RawScroll>, LevelError> {
    let named = reader.named_chunk_start(format, format.scroll_tag(), format.scroll_ver())?;

    let count = reader.read_u16()?;
    let mut scrolls = Vec::with_capacity(count as usize);

    for _ in 0..count {
        reader.read_record_name(named, "scrolls")?;
        let position_x = reader.read_u16()?;
        let position_y = reader.read_u16()?;
        let direction = reader.read_u32()?;
        let action = reader.read_u32()?;
        let obstacle_index = reader.read_u16()?;
        let sector = reader.read_u16()?;
        let layer = reader.read_u16()?;

        // Presence per difficulty level (3 bools = 3 bytes)
        let presence = [
            reader.read_bool()?,
            reader.read_bool()?,
            reader.read_bool()?,
        ];
        let tutorial = reader.read_bool()?;
        let force_visible = reader.read_bool()?;

        // Script data loaded from the stream
        let has_script = reader.read_bool()?;
        let script_class = if has_script {
            Some(reader.read_string()?)
        } else {
            None
        };

        scrolls.push(RawScroll {
            position_x,
            position_y,
            direction,
            action,
            obstacle_index,
            sector,
            layer,
            presence,
            tutorial,
            force_visible,
            script_class,
        });
    }

    reader.chunk_end()?;
    Ok(scrolls)
}

// ── Proto-level chunk readers ───────────────────────────────────────

/// Read MATERIAL/MAT/TEXT chunk.
///
/// Format: u16 count, then per sector: u8 material + sector polygon.
fn read_material_sectors(
    reader: &mut ChunkReader,
    format: LevelFormat,
) -> Result<Vec<RawMaterialSector>, LevelError> {
    reader.chunk_start(format.material_tag(), format.material_ver())?;

    let count = reader.read_u16()?;
    let mut sectors = Vec::with_capacity(count as usize);

    for _ in 0..count {
        let material = reader.read_u8()?;
        let polygon = read_sector_polygon(reader, format)?;
        sectors.push(RawMaterialSector { material, polygon });
    }

    reader.chunk_end()?;
    Ok(sectors)
}

/// Read LIGHT/LZ/DARK chunk.
///
/// Format: u16 count, then per sector: u16 layer + sector polygon + u32 ambience.
fn read_light_sectors(
    reader: &mut ChunkReader,
    format: LevelFormat,
) -> Result<Vec<RawLightSector>, LevelError> {
    reader.chunk_start(format.light_tag(), format.light_ver())?;

    let count = reader.read_u16()?;
    let mut sectors = Vec::with_capacity(count as usize);

    for _ in 0..count {
        let layer = reader.read_u16()?;
        let polygon = read_sector_polygon(reader, format)?;
        let ambience = reader.read_u32()?;
        sectors.push(RawLightSector {
            layer,
            polygon,
            ambience,
        });
    }

    reader.chunk_end()?;
    Ok(sectors)
}

/// Read BOND/007 chunk (elevation lines).
///
/// Format: u16 count, then per line:
/// - 4 x i16 (point A x,y + point B x,y)
/// - 2 x u16 (right/left obstacle index)
/// - u16 layer
fn read_elevation_lines(
    reader: &mut ChunkReader,
    format: LevelFormat,
) -> Result<Vec<RawElevationLine>, LevelError> {
    reader.chunk_start(format.bond_tag(), format.bond_ver())?;

    let count = reader.read_u16()?;
    let mut lines = Vec::with_capacity(count as usize);

    for _ in 0..count {
        let ax = reader.read_i16()?;
        let ay = reader.read_i16()?;
        let bx = reader.read_i16()?;
        let by = reader.read_i16()?;
        let right_obstacle_index = reader.read_u16()?;
        let left_obstacle_index = reader.read_u16()?;
        let layer = reader.read_u16()?;

        lines.push(RawElevationLine {
            point_a: (ax, ay),
            point_b: (bx, by),
            precise_points: None,
            right_obstacle_index,
            left_obstacle_index,
            layer,
        });
    }

    reader.chunk_end()?;
    Ok(lines)
}

/// Read MASK/FACE chunk.
///
/// Format: u16 count, then per mask: u16 layer + mask data.
fn read_masks(reader: &mut ChunkReader, format: LevelFormat) -> Result<Vec<RawMask>, LevelError> {
    reader.chunk_start(format.mask_tag(), format.mask_ver())?;

    let count = reader.read_u16()?;
    let mut masks = Vec::with_capacity(count as usize);

    for _ in 0..count {
        let layer = reader.read_u16()?;
        let mask = read_one_mask(reader, format)?;
        masks.push(RawMask { layer, ..mask });
    }

    reader.chunk_end()?;
    Ok(masks)
}

/// Read a single mask from the prototype stream.
fn read_one_mask(reader: &mut ChunkReader, format: LevelFormat) -> Result<RawMask, LevelError> {
    let mut mask_type = reader.read_u8()?;

    let is_character = (mask_type & MASK_CHARACTER) != 0;
    let is_projectile = (mask_type & MASK_PROJECTILE) != 0;
    let is_obstacle = (mask_type & MASK_OBSTACLE) != 0;

    let character_polyline = if is_character {
        reader.read_padding_if_fullgame(format)?;
        let count = reader.read_u16()?;
        let mut pts = Vec::with_capacity(count as usize);
        for _ in 0..count {
            pts.push((reader.read_i16()?, reader.read_i16()?));
        }
        reader.read_padding_if_fullgame(format)?;
        Some(pts)
    } else {
        None
    };

    let projectile_polyline = if is_projectile {
        reader.read_padding_if_fullgame(format)?;
        let count = reader.read_u16()?;
        let mut pts = Vec::with_capacity(count as usize);
        for _ in 0..count {
            pts.push((reader.read_i16()?, reader.read_i16()?));
        }
        reader.read_padding_if_fullgame(format)?;
        Some(pts)
    } else {
        None
    };

    let box_x = reader.read_i16()?;
    let box_y = reader.read_i16()?;
    let box_w = reader.read_i16()?;
    let box_h = reader.read_i16()?;

    let mask_size = reader.read_u16()?;
    let mask_data = reader.read_bytes(mask_size as usize)?;

    let obstacle_indices = if is_obstacle {
        let count = reader.read_u16()?;
        if count == 0 {
            // An obstacle-typed mask with zero obstacles is malformed level
            // data; clear the projectile bit so the mask still loads but is
            // demoted to non-projectile.
            tracing::warn!(
                "VERBOTEN: Obstacle-mask with no obstacle associated; clearing MASK_PROJECTILE"
            );
            mask_type &= !MASK_PROJECTILE;
        }
        let mut indices = Vec::with_capacity(count as usize);
        for _ in 0..count {
            indices.push(reader.read_u16()?);
        }
        indices
    } else {
        Vec::new()
    };

    Ok(RawMask {
        layer: 0, // filled in by caller
        mask_type,
        character_polyline,
        projectile_polyline,
        box_top_left: (box_x, box_y),
        box_size: (box_w, box_h),
        mask_data,
        obstacle_indices,
    })
}

/// Result of parsing the SIGHT chunk: the obstacle list plus the
/// subset of `material_sectors` indices that the chunk flags as
/// runtime-active.
///
/// Only the materials whose index is listed here get registered into
/// the fast-grid's per-block SECTOR_SOUND buckets at layer 0, so only
/// they participate in spatial material-lookup queries (footstep
/// detection, projectile water/hole impact-material lookup, etc.).
/// Material sectors present in CHUNK_MATERIAL but absent from this list
/// are spatially invisible.
#[derive(Debug, Clone, Default)]
pub struct SightChunk {
    pub obstacles: Vec<RawSightObstacle>,
    pub material_indices: Vec<u16>,
}

/// Read SGHT/WOAW chunk (sight obstacles).
///
/// Format: u16 num_material_indices + indices, then u16 num_obstacles + obstacles.
fn read_sight_obstacles(
    reader: &mut ChunkReader,
    format: LevelFormat,
) -> Result<SightChunk, LevelError> {
    reader.chunk_start(format.sight_tag(), format.sight_ver())?;

    // Material sector indices (used at runtime to associate materials)
    let num_material_indices = reader.read_u16()?;
    let mut material_indices = Vec::with_capacity(num_material_indices as usize);
    for _ in 0..num_material_indices {
        material_indices.push(reader.read_u16()?);
    }

    let count = reader.read_u16()?;
    let mut obstacles = Vec::with_capacity(count as usize);

    for _ in 0..count {
        obstacles.push(read_one_sight_obstacle(reader)?);
    }

    reader.chunk_end()?;
    Ok(SightChunk {
        obstacles,
        material_indices,
    })
}

/// Read a single sight obstacle from the prototype stream.
fn read_one_sight_obstacle(reader: &mut ChunkReader) -> Result<RawSightObstacle, LevelError> {
    let num_points = reader.read_u16()?;
    let mut points = Vec::with_capacity(num_points as usize);
    for _ in 0..num_points {
        let x = reader.read_f32()?;
        let y = reader.read_f32()?;
        let mut z_bottom = reader.read_f32()?;
        // Level-editor quirk: snap tiny non-zero z_bottom to 0 so the
        // on_ground flag stays true.
        if z_bottom < 0.1 {
            z_bottom = 0.0;
        }
        let z_top = reader.read_f32()?;
        points.push(RawObstaclePoint {
            x,
            y,
            z_bottom,
            z_top,
        });
    }

    // Bounding box (6 floats: point1 x,y,z + point2 x,y,z) — read for
    // stream alignment but discarded. The original game also reseeds the
    // box from the per-point Add3DPoint calls; the Rust SightObstacle
    // computes its bounding boxes the same way from `points`.
    let _ = reader.read_f32()?;
    let _ = reader.read_f32()?;
    let _ = reader.read_f32()?;
    let _ = reader.read_f32()?;
    let _ = reader.read_f32()?;
    let _ = reader.read_f32()?;

    // Projection area
    let is_projection = reader.read_bool()?;
    let projection_area = if is_projection {
        Some((reader.read_u16()?, reader.read_u16()?))
    } else {
        None
    };

    let opaque = reader.read_bool()?;
    let solid = reader.read_bool()?;
    let mouse = reader.read_bool()?;
    let show_shadow_polygon = reader.read_bool()?;

    let default_material = reader.read_u8()?;

    let num_materials = reader.read_u16()?;
    let mut material_indices = Vec::with_capacity(num_materials as usize);
    for _ in 0..num_materials {
        material_indices.push(reader.read_u16()?);
    }

    Ok(RawSightObstacle {
        initial_active: None,
        points,
        projection_plane: None,
        projection_area,
        opaque,
        solid,
        mouse,
        show_shadow_polygon,
        default_material,
        material_indices,
    })
}

/// Read SND/LOUD chunk (sound sources).
fn read_sound_sources(
    reader: &mut ChunkReader,
    format: LevelFormat,
) -> Result<Vec<RawSoundSource>, LevelError> {
    reader.chunk_start(format.sound_tag(), format.sound_ver())?;

    let count = reader.read_u16()?;
    let mut sources = Vec::with_capacity(count as usize);

    for _ in 0..count {
        let id = reader.read_i32()?;
        let active = reader.read_bool()?;
        let source_kind = reader.read_u8()?;

        let delayed_params = if source_kind == SOUND_KIND_DELAYED {
            Some((
                reader.read_u16()?, // min_delay
                reader.read_u16()?, // max_delay
                reader.read_u16()?, // delay_stepping
            ))
        } else {
            None
        };

        let global = reader.read_bool()?;

        let (
            inner_distance,
            outer_distance,
            polyline,
            inner_volume,
            outer_volume,
            noise_covering_distance,
        ) = if !global {
            let inner = reader.read_u16()?;
            let outer = reader.read_u16()?;

            reader.read_padding_if_fullgame(format)?;

            let num_pts = reader.read_u16()?;
            let mut poly = Vec::with_capacity(num_pts as usize);
            for _ in 0..num_pts {
                poly.push((reader.read_i16()?, reader.read_i16()?));
            }

            reader.read_padding_if_fullgame(format)?;

            let inner_vol = reader.read_u16()?;
            let outer_vol = reader.read_u16()?;
            let noise_dist = reader.read_u16()?;

            (
                Some(inner),
                Some(outer),
                Some(poly),
                Some(inner_vol),
                Some(outer_vol),
                Some(noise_dist),
            )
        } else {
            (None, None, None, None, None, None)
        };

        let altitude = reader.read_u8()?;
        let ambience_filter = reader.read_u32()?;

        sources.push(RawSoundSource {
            id,
            active,
            source_kind,
            delayed_params,
            global,
            inner_distance,
            outer_distance,
            polyline,
            polyline_breaks: Vec::new(),
            inner_volume,
            outer_volume,
            noise_covering_distance,
            altitude,
            ambience_filter,
        });
    }

    reader.chunk_end()?;
    Ok(sources)
}

/// Read JZ/PPPP chunk (jump zones + jump line pairs).
fn read_jump_stuff(
    reader: &mut ChunkReader,
    format: LevelFormat,
) -> Result<(Vec<RawJumpZone>, Vec<RawJumpLinePair>), LevelError> {
    reader.chunk_start(format.jump_tag(), format.jump_ver())?;

    // Jump zones
    let num_zones = reader.read_u16()?;
    let mut jump_zones = Vec::with_capacity(num_zones as usize);
    for _ in 0..num_zones {
        let polygon = read_sector_polygon(reader, format)?;
        let sector = reader.read_u16()?;
        let layer = reader.read_u16()?;
        let helper_needed = reader.read_bool()?;
        jump_zones.push(RawJumpZone {
            polygon,
            sector,
            layer,
            helper_needed,
        });
    }

    // Jump line pairs
    let num_pairs = reader.read_u16()?;
    let mut jump_line_pairs = Vec::with_capacity(num_pairs as usize);
    for _ in 0..num_pairs {
        let line1 = read_one_jump_line(reader)?;
        let line2 = read_one_jump_line(reader)?;
        let jump_long = reader.read_bool()?;
        jump_line_pairs.push(RawJumpLinePair {
            line1,
            line2,
            jump_long,
        });
    }

    reader.chunk_end()?;
    Ok((jump_zones, jump_line_pairs))
}

/// Read a single jump line from the prototype stream.
fn read_one_jump_line(reader: &mut ChunkReader) -> Result<RawJumpLine, LevelError> {
    let ax = reader.read_i16()?;
    let ay = reader.read_i16()?;
    let az = reader.read_i16()?;
    let bx = reader.read_i16()?;
    let by = reader.read_i16()?;
    let bz = reader.read_i16()?;
    let jump_zone_index = reader.read_u16()?;
    Ok(RawJumpLine {
        point_a: (ax, ay, az),
        point_b: (bx, by, bz),
        jump_zone_index,
    })
}

/// Read a single door from the prototype stream.
fn read_one_door(reader: &mut ChunkReader, format: LevelFormat) -> Result<RawDoor, LevelError> {
    let door_type = reader.read_u8()?;
    let active = reader.read_bool()?;
    let locked_pc = reader.read_bool()?;
    let unlockable = reader.read_bool()?;
    let locked_npc_villain = reader.read_bool()?;
    let locked_npc_civilian = reader.read_bool()?;
    let locked_pc_after_patch = reader.read_bool()?;
    let unlockable_after_patch = reader.read_bool()?;
    let locked_npc_villain_after_patch = reader.read_bool()?;
    let locked_npc_civilian_after_patch = reader.read_bool()?;

    // Door clickable sector
    let door_sector = read_sector_polygon(reader, format)?;

    // Out point + sector/layer
    let out_x = reader.read_i16()?;
    let out_y = reader.read_i16()?;
    let sector_out = reader.read_u16()?;
    let layer_out = reader.read_u16()?;

    // Mid point
    let mid_x = reader.read_i16()?;
    let mid_y = reader.read_i16()?;

    // In point + sector/layer
    let in_x = reader.read_i16()?;
    let in_y = reader.read_i16()?;
    let sector_in = reader.read_u16()?;
    let layer_in = reader.read_u16()?;

    Ok(RawDoor {
        approach_prepared: false,
        passage_states: Vec::new(),
        world_endpoints: None,
        door_type,
        active,
        locked_pc,
        unlockable,
        locked_npc_villain,
        locked_npc_civilian,
        locked_pc_after_patch,
        unlockable_after_patch,
        locked_npc_villain_after_patch,
        locked_npc_civilian_after_patch,
        door_sector,
        point_out: (out_x, out_y),
        sector_out,
        layer_out,
        point_mid: (mid_x, mid_y),
        point_in: (in_x, in_y),
        sector_in,
        layer_in,
    })
}

/// Read LIFT/AZ chunk.
fn read_lifts(reader: &mut ChunkReader, format: LevelFormat) -> Result<Vec<RawLift>, LevelError> {
    reader.chunk_start(format.lift_tag(), format.lift_ver())?;

    let count = reader.read_u16()?;
    let mut lifts = Vec::with_capacity(count as usize);

    for _ in 0..count {
        let motion_area_index = reader.read_u16()?;
        // Layer field — read for stream alignment but unused; the
        // motion-area drives layer attribution at runtime.
        let _layer = reader.read_u16()?;

        // Lift-sector prototype initialization.
        let lift_type = reader.read_u8()?;

        // Clickable associated sector: parsed for stream
        // alignment but discarded — the original game's lift initialization
        // path that would register this polygon as a mouse-pick sector
        // has its associated-sector additions disabled
        // inactive in the original game, so the polygon carries no runtime
        // meaning.  See `engine/level_loading.rs::initialize_motion_from_level_data`.
        let _click_sector = read_sector_polygon(reader, format)?;

        // Doors
        let num_doors = reader.read_u16()?;
        let mut doors = Vec::with_capacity(num_doors as usize);
        for _ in 0..num_doors {
            doors.push(read_one_door(reader, format)?);
        }

        let direction = reader.read_i16()?;

        lifts.push(RawLift {
            motion_area_index,
            lift_type,
            doors,
            direction,
            endpoint_doors: None,
            physical_navigation: None,
        });
    }

    reader.chunk_end()?;
    Ok(lifts)
}

/// Read BUIL/FARM chunk (buildings).
fn read_buildings(
    reader: &mut ChunkReader,
    format: LevelFormat,
) -> Result<Vec<RawBuildingEntry>, LevelError> {
    reader.chunk_start(format.building_tag(), format.building_ver())?;

    let count = reader.read_u16()?;
    let mut buildings = Vec::with_capacity(count as usize);

    for _ in 0..count {
        let is_building = reader.read_bool()?;

        if is_building {
            // Building sector: 16-bit door count followed by doors
            let num_doors = reader.read_u16()?;
            let mut doors = Vec::with_capacity(num_doors as usize);
            for _ in 0..num_doors {
                doors.push(read_one_door(reader, format)?);
            }
            buildings.push(RawBuildingEntry::Building { doors });
        } else {
            // Standalone doors
            let num_doors = reader.read_u16()?;
            let mut doors = Vec::with_capacity(num_doors as usize);
            for _ in 0..num_doors {
                doors.push(read_one_door(reader, format)?);
            }
            buildings.push(RawBuildingEntry::StandaloneDoors { doors });
        }
    }

    reader.chunk_end()?;
    Ok(buildings)
}

// ── Mission chunk readers ──────────────────────────────────────────

/// Read SCRP/GULP chunk (script objects: points + sectors).
fn read_script_objects(
    reader: &mut ChunkReader,
    format: LevelFormat,
) -> Result<RawScriptObjects, LevelError> {
    let named = reader.named_chunk_start(format, format.script_tag(), format.script_ver())?;

    // Script points
    let num_points = reader.read_u16()?;
    let mut points = Vec::with_capacity(num_points as usize);
    for _ in 0..num_points {
        reader.read_record_name(named, "points")?;
        let x = reader.read_i16()?;
        let y = reader.read_i16()?;
        let sector = reader.read_u16()?;
        let layer = reader.read_u16()?;
        points.push(RawScriptPoint {
            x,
            y,
            sector,
            layer,
        });
    }

    // Script sectors
    let num_sectors = reader.read_u16()?;
    let mut sectors = Vec::with_capacity(num_sectors as usize);
    for _ in 0..num_sectors {
        reader.read_record_name(named, "sectors")?;
        let polygon = read_sector_polygon(reader, format)?;
        let sector_ref = reader.read_u16()?;
        let layer = reader.read_u16()?;
        let script_associated = reader.read_bool()?;
        let script_class = if script_associated {
            let string_length = reader.read_u16()?;
            let bytes = reader.read_bytes(string_length as usize)?;
            Some(String::from_utf8_lossy(&bytes).into_owned())
        } else {
            None
        };
        sectors.push(RawScriptSector {
            polygon,
            sector_ref,
            layer,
            script_class,
        });
    }

    reader.chunk_end()?;

    tracing::info!(
        "SCRIPT chunk: {} points, {} sectors",
        points.len(),
        sectors.len(),
    );

    // The mission stream chunk only carries points + sectors.  Lines come
    // from the dead old-level script-objects loader, which is commented
    // out; leave the slab empty so the in-memory layout still preserves
    // the `[points][lines][sectors]` ordering.
    let lines = Vec::new();
    Ok(RawScriptObjects {
        points,
        lines,
        sectors,
    })
}

/// Read GUYS/CAVE chunk (building tenants).
///
/// Format: u16 num_buildings, then per building:
/// - u16 num_tenants + u16 element_index per tenant
/// - bool arrow_reserve
fn read_building_tenants(
    reader: &mut ChunkReader,
    format: LevelFormat,
) -> Result<Vec<RawBuildingTenants>, LevelError> {
    reader.chunk_start(format.tenant_tag(), format.tenant_ver())?;

    let count = reader.read_u16()?;
    let mut tenants = Vec::with_capacity(count as usize);

    for _ in 0..count {
        let num_tenants = reader.read_u16()?;
        let mut tenant_element_indices = Vec::with_capacity(num_tenants as usize);
        for _ in 0..num_tenants {
            tenant_element_indices.push(reader.read_u16()?);
        }
        let arrow_reserve = reader.read_bool()?;
        tenants.push(RawBuildingTenants {
            tenant_element_indices,
            arrow_reserve,
        });
    }

    reader.chunk_end()?;
    Ok(tenants)
}

/// Read the CART/TING chunk as a mobile mission element.
///
/// All released missions use the same narrow subset: one masked cart sprite,
/// no local sight obstacles, a motion polygon, and a hiking-path reference.
/// Unsupported Spellbound-engine variants fail explicitly so they cannot be
/// mistaken for parity with shipped Robin Hood data.
fn read_mobile_elements(
    reader: &mut ChunkReader,
    format: LevelFormat,
) -> Result<Vec<RawMobileElement>, LevelError> {
    reader.chunk_start(format.mobile_tag(), format.mobile_ver())?;
    let count = reader.read_u16()?;
    let mut elements = Vec::with_capacity(count as usize);

    for mobile_index in 0..count {
        reader.chunk_start(format.animation_tag(), format.animation_ver())?;
        let sprite_count = reader.read_u16()?;
        let mut sprites = Vec::with_capacity(sprite_count as usize);
        for _ in 0..sprite_count {
            sprites.push(read_element_fx(reader, format)?);
        }
        reader.chunk_end()?;

        reader.chunk_start(format.sight_tag(), format.sight_ver())?;
        let sight_count = reader.read_u16()?;
        if sight_count != 0 {
            return Err(LevelError::UnsupportedMobileData(format!(
                "mobile {mobile_index} embeds {sight_count} sight obstacles; released missions embed none"
            )));
        }
        reader.chunk_end()?;

        let motion_polygon = read_sector_polygon(reader, format)?;
        let editor_anchor = (reader.read_i16()?, reader.read_i16()?);
        let hook_point = if reader.read_bool()? {
            Some((reader.read_i16()?, reader.read_i16()?))
        } else {
            None
        };
        let barrel_point = if reader.read_bool()? {
            Some((reader.read_i16()?, reader.read_i16()?))
        } else {
            None
        };
        let path_index = reader.read_u16()?;
        let start_waypoint = reader.read_u32()?;
        let stop_waypoint = reader.read_i32()?;
        let obstacle_index = reader.read_u16()?;

        if sprites.len() != 1 {
            return Err(LevelError::UnsupportedMobileData(format!(
                "mobile {mobile_index} has {} sprites; every released cart has exactly one",
                sprites.len()
            )));
        }
        if hook_point.is_some() || barrel_point.is_some() {
            return Err(LevelError::UnsupportedMobileData(format!(
                "mobile {mobile_index} is hookable or a barrel; released missions only use chariots"
            )));
        }
        if obstacle_index != u16::MAX {
            return Err(LevelError::UnsupportedMobileData(format!(
                "mobile {mobile_index} references projection obstacle {obstacle_index}; released chariots use 0xffff"
            )));
        }

        elements.push(RawMobileElement {
            sprites,
            motion_polygon,
            editor_anchor,
            hook_point,
            barrel_point,
            path_index,
            start_waypoint,
            stop_waypoint,
            obstacle_index,
        });
    }

    reader.chunk_end()?;
    Ok(elements)
}

/// Read PWAY/RAIL chunk (hiking/patrol paths).
///
/// Format:
/// - u16 num_paths
/// - Per path: u16 num_waypoints, then per waypoint:
///   - i16 x, i16 y, u16 sector, u16 level
///   - bool command_is_script, u16 size_of_data
///   - If size_of_data > 0: script string or raw macro bytes
fn read_hiking_paths(
    reader: &mut ChunkReader,
    format: LevelFormat,
) -> Result<Vec<RawHikingPath>, LevelError> {
    let named = reader.named_chunk_start(format, format.path_tag(), format.path_ver())?;

    let num_paths = reader.read_u16()?;
    let mut paths = Vec::with_capacity(num_paths as usize);

    for _ in 0..num_paths {
        reader.read_record_name(named, "patrols")?;
        let num_waypoints = reader.read_u16()?;
        let mut waypoints = Vec::with_capacity(num_waypoints as usize);

        for _ in 0..num_waypoints {
            let x = reader.read_i16()?;
            let y = reader.read_i16()?;
            let sector = reader.read_u16()?;
            let level = reader.read_u16()?;
            let command_is_script = reader.read_bool()?;
            let size_of_data = reader.read_u16()?;

            let command = if size_of_data > 0 {
                let data = reader.read_bytes(size_of_data as usize)?;
                if command_is_script {
                    // The on-disk form is null-terminated raw bytes.
                    let s = String::from_utf8_lossy(&data)
                        .trim_end_matches('\0')
                        .to_owned();
                    WaypointCommand::Script(s)
                } else {
                    WaypointCommand::Macro(data)
                }
            } else {
                WaypointCommand::None
            };

            waypoints.push(RawWaypoint {
                x,
                y,
                sector,
                level,
                command,
            });
        }

        paths.push(RawHikingPath { waypoints });
    }

    reader.chunk_end()?;
    Ok(paths)
}

// ── TACTIC chunk reader ─────────────────────────────────────────────

/// Read the TACTIC (AI /HIRN) chunk containing AI tactical data.
fn read_tactic_data(
    reader: &mut ChunkReader,
    format: LevelFormat,
) -> Result<RawTacticData, LevelError> {
    reader.chunk_start(format.tactic_tag(), format.tactic_ver())?;

    let num_groups = reader.read_u16()?;

    let mut reinforcement_points = Vec::new();
    let mut ambush_points = Vec::new();
    let mut seek_points = Vec::new();
    let mut archery_sectors = Vec::new();

    for _ in 0..num_groups {
        let tag = reader.peek_next_chunk()?;

        if tag == *format.reinforcement_tag() {
            reinforcement_points = read_reinforcement_points(reader, format)?;
        } else if tag == *format.ambush_tag() {
            ambush_points = read_ambush_points(reader, format)?;
        } else if tag == *format.search_tag() {
            seek_points = read_seek_points(reader, format)?;
        } else if tag == *format.archery_tag() {
            archery_sectors = read_archery_sectors(reader, format)?;
        } else {
            let name = tag_str(&tag);
            tracing::warn!("TACTIC: skipping unknown sub-chunk '{}'", name);
            reader.skip_chunk()?;
        }
    }

    reader.chunk_end()?;

    tracing::info!(
        "TACTIC chunk: {} reinforcements, {} ambushes, {} seeks, {} archery sectors",
        reinforcement_points.len(),
        ambush_points.len(),
        seek_points.len(),
        archery_sectors.len(),
    );

    Ok(RawTacticData {
        reinforcement_points,
        ambush_points,
        seek_points,
        archery_sectors,
    })
}

/// Read reinforcement points from the REIN/POW sub-chunk.
fn read_reinforcement_points(
    reader: &mut ChunkReader,
    format: LevelFormat,
) -> Result<Vec<RawReinforcementPoint>, LevelError> {
    reader.chunk_start(format.reinforcement_tag(), format.reinforcement_ver())?;

    let count = reader.read_u16()?;
    let mut points = Vec::with_capacity(count as usize);

    for _ in 0..count {
        let x = reader.read_i16()?;
        let y = reader.read_i16()?;
        let direction = reader.read_u32()?;
        let action = reader.read_u32()?;
        let obstacle_index = reader.read_u16()?;
        let sector = reader.read_u16()?;
        let layer = reader.read_u16()?;

        points.push(RawReinforcementPoint {
            x,
            y,
            direction,
            action,
            obstacle_index,
            sector,
            layer,
        });
    }

    reader.chunk_end()?;
    Ok(points)
}

/// Read ambush points from the AMBU/BUSH sub-chunk.
fn read_ambush_points(
    reader: &mut ChunkReader,
    format: LevelFormat,
) -> Result<Vec<RawAmbushPoint>, LevelError> {
    reader.chunk_start(format.ambush_tag(), format.ambush_ver())?;

    let count = reader.read_u16()?;
    let mut points = Vec::with_capacity(count as usize);

    for _ in 0..count {
        let x = reader.read_i16()?;
        let y = reader.read_i16()?;
        let sector = reader.read_u16()?;
        let level = reader.read_u16()?;

        points.push(RawAmbushPoint {
            x,
            y,
            sector,
            level,
        });
    }

    reader.chunk_end()?;
    Ok(points)
}

/// Read seek/search points from the SEAR/HOLE sub-chunk.
fn read_seek_points(
    reader: &mut ChunkReader,
    format: LevelFormat,
) -> Result<Vec<RawSeekPoint>, LevelError> {
    reader.chunk_start(format.search_tag(), format.search_ver())?;

    let count = reader.read_u16()?;
    let mut points = Vec::with_capacity(count as usize);

    for _ in 0..count {
        let x = reader.read_i16()?;
        let y = reader.read_i16()?;
        let sector = reader.read_u16()?;
        let level = reader.read_u16()?;
        let direction = reader.read_u16()?;

        points.push(RawSeekPoint {
            x,
            y,
            sector,
            level,
            direction,
        });
    }

    reader.chunk_end()?;
    Ok(points)
}

/// Read archery sectors from the ARCH/NLIP sub-chunk.
fn read_archery_sectors(
    reader: &mut ChunkReader,
    format: LevelFormat,
) -> Result<Vec<RawArcherySector>, LevelError> {
    reader.chunk_start(format.archery_tag(), format.archery_ver())?;

    let count = reader.read_u16()?;
    let mut sectors = Vec::with_capacity(count as usize);

    for _ in 0..count {
        let sector_ref = reader.read_u16()?;
        let _dummy = reader.read_u16()?; // unused dummy field

        let polygon = read_sector_polygon(reader, format)?;

        let num_points = reader.read_u16()?;
        let mut points = Vec::with_capacity(num_points as usize);

        for _ in 0..num_points {
            let x = reader.read_u16()?;
            let y = reader.read_u16()?;
            let sector = reader.read_u16()?;
            let _dummy = reader.read_u16()?; // unused dummy field
            let is_shooting_point = reader.read_bool()?;
            let direction = reader.read_u16()?;

            points.push(RawArcheryPoint {
                x,
                y,
                sector,
                is_shooting_point,
                direction,
            });
        }

        sectors.push(RawArcherySector {
            sector_ref,
            polygon,
            points,
        });
    }

    reader.chunk_end()?;
    Ok(sectors)
}

// ═══════════════════════════════════════════════════════════════════
//  Tests
// ═══════════════════════════════════════════════════════════════════

/// Bound the scalar triple product error from independently rounded plane
/// anchors and receiver vertices. Steep planes amplify XY quantization into
/// height error; the bound must include uncertainty in the plane itself.
fn receiving_plane_roundoff(points: [[f32; 3]; 3], position: [f64; 3]) -> f64 {
    let half_ulp = |value: f64| {
        let value = value as f32;
        let up = f64::from(value.next_up()) - f64::from(value);
        let down = f64::from(value) - f64::from(value.next_down());
        match (up.is_finite(), down.is_finite()) {
            (true, true) => up.max(down) * 0.5,
            (true, false) => up * 0.5,
            (false, true) => down * 0.5,
            (false, false) => 0.0, // Nonfinite coordinates are rejected separately.
        }
    };
    let [a, b, c] = points.map(|point| point.map(f64::from));
    let difference = |point: [f64; 3]| std::array::from_fn::<_, 3, _>(|i| point[i] - a[i]);
    let uncertainty =
        |point: [f64; 3]| std::array::from_fn::<_, 3, _>(|i| half_ulp(point[i]) + half_ulp(a[i]));
    let (u, v, w) = (difference(b), difference(c), difference(position));
    let (eu, ev, ew) = (uncertainty(b), uncertainty(c), uncertainty(position));
    (0..3)
        .map(|i| {
            let (j, k) = ((i + 1) % 3, (i + 2) % 3);
            let normal = u[j] * v[k] - u[k] * v[j];
            let error = u[j].abs() * ev[k]
                + v[k].abs() * eu[j]
                + eu[j] * ev[k]
                + u[k].abs() * ev[j]
                + v[j].abs() * eu[k]
                + eu[k] * ev[j];
            normal.abs() * ew[i] + error * w[i].abs() + error * ew[i]
        })
        .sum()
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::fs;

    #[test]
    fn steep_receiving_plane_accepts_roundoff_but_rejects_height_mismatch() {
        let mut descriptor: serde_json::Value = serde_json::from_slice(include_bytes!(
            "../../robin_engine/tests/fixtures/asset-multi-plane-region.level.json"
        ))
        .unwrap();
        let plane = [
            [2179.8606, 2501.1649911439167, 0.31300002],
            [2188.0015, 2495.2638511439172, 160.001],
            [2219.445, 2508.491591143917, 0.31300002],
        ];
        let mut receiver = serde_json::json!({
            "projection_plane": plane,
            "points": [
                {"x":2197.836996078491,"y":2497.0842840945074,
                 "z_bottom":160.00099971645568,"z_top":160.00099971645568},
                {"x":2218.9999980926514,"y":2501.001303177849,
                 "z_bottom":160.00099990941612,"z_top":160.00099990941612},
                {"x":2218.0005311965942,"y":2508.2242371893008,
                 "z_bottom":0.3130004263000501,"z_top":0.3130004263000501}
            ],
            "projection_area": [0,0], "opaque":false, "solid":false,
            "mouse":true, "show_shadow_polygon":false,
            "default_material":4, "material_indices":[]
        });
        let obstacles = descriptor["asset_geometry"]["sight_obstacles"]
            .as_array_mut()
            .unwrap();
        let index = obstacles.len();
        obstacles.push(receiver.clone());
        LoadedLevel::hackable_from_json(&serde_json::to_vec(&descriptor).unwrap()).unwrap();
        for offset in [-0.1, 0.1] {
            receiver["points"][0]["z_top"] = (160.00099971645568 + offset).into();
            receiver["points"][0]["z_bottom"] = (160.00099971645568 + offset).into();
            descriptor["asset_geometry"]["sight_obstacles"][index] = receiver.clone();
            assert_eq!(
                LoadedLevel::hackable_from_json(&serde_json::to_vec(&descriptor).unwrap())
                    .unwrap_err(),
                "invalid asset receiving plane"
            );
        }
    }

    #[test]
    #[ignore = "requires ROBIN_COMPILED_GEOMETRY pointing to an exported descriptor"]
    fn exported_precise_motion_obstacles_validate() {
        let bytes = fs::read(std::env::var("ROBIN_COMPILED_GEOMETRY").unwrap()).unwrap();
        LoadedLevel::hackable_from_json(&bytes).unwrap();
    }

    #[test]
    fn precise_obstacles_require_the_same_grid_footprint() {
        let mut obstacle = RawMotionObstacle {
            state_id: 4,
            polygon: SectorPolygon {
                points: vec![(0, 0), (10, 0), (10, 10), (0, 10)],
            },
            precise_polygon: vec![[-0.5, 0.25], [10.25, 0.25], [10.25, 10.25], [-0.5, 10.25]],
        };
        obstacle.validate_precise_polygon().unwrap();
        assert_eq!(obstacle.state_id, 4);
        let mut spike = obstacle.clone();
        spike.precise_polygon = vec![
            [0.1, 0.1],
            [10.1, 0.1],
            [10.1, 10.1],
            [5.3, 10.1],
            [5.2, 12.1],
            [5.1, 10.1],
            [0.1, 10.1],
        ];
        spike.validate_precise_polygon().unwrap();
        obstacle.precise_polygon[0][0] = -0.501;
        assert!(obstacle.validate_precise_polygon().is_err());
        obstacle.precise_polygon[0][0] = f64::NAN;
        assert!(obstacle.validate_precise_polygon().is_err());
        obstacle.precise_polygon = vec![[0., 0.], [10., 10.], [10., 0.], [0., 10.]];
        assert!(obstacle.validate_precise_polygon().is_err());
        obstacle.precise_polygon.clear();
        obstacle.validate_precise_polygon().unwrap();
    }

    #[test]
    fn precise_landing_corner_survives_a_rounding_crossing() {
        let mut area: RawMotionArea = serde_json::from_str(include_str!(
            "../../../level-editor/shared/test-fixtures/rounded-stair-landing-corner.json"
        ))
        .unwrap();
        validate_precise_motion_polygon(&area.polygon, &area.precise_polygon).unwrap();
        area.polygon.points[0].0 += 2;
        assert!(validate_precise_motion_polygon(&area.polygon, &area.precise_polygon).is_err());
    }

    #[test]
    fn precise_area_boundaries_require_the_same_grid_footprint() {
        let mut area: RawMotionArea = serde_json::from_value(serde_json::json!({
            "is_lift": false, "state_id": 0, "flags": 0, "skeleton_segments": [], "obstacles": [],
            "polygon": {"points": [[0,0], [10,0], [10,10], [0,10]]},
            "precise_polygon": [[0,0], [10.25,0], [10.25,10.25], [0,10.25]]
        }))
        .unwrap();
        validate_precise_motion_polygon(&area.polygon, &area.precise_polygon).unwrap();
        area.precise_polygon[1][0] = 10.6;
        assert!(validate_precise_motion_polygon(&area.polygon, &area.precise_polygon).is_err());
    }

    #[test]
    fn compiled_scenery_animations_preserve_placement_and_display_rules() {
        let mut descriptor: serde_json::Value = serde_json::from_slice(include_bytes!(
            "../../robin_engine/tests/fixtures/asset-multi-plane-region.level.json"
        ))
        .unwrap();
        let animation = serde_json::json!({
            "sprite": {"frame_profile_name": "torch", "profile_name": "burning",
                "position_x": 230, "position_y": 350, "elevation": 40},
            "blit_type": 1, "active": true, "force_display": false,
            "display_polyline": [[220, 400], [260, 410]]
        });
        descriptor["asset_geometry"]["animations"] = serde_json::json!([animation]);
        let loaded =
            LoadedLevel::hackable_from_json(&serde_json::to_vec(&descriptor).unwrap()).unwrap();
        assert_eq!(
            serde_json::to_value(&loaded.proto.animations[0]).unwrap(),
            animation
        );
        assert!(loaded.mission.soldiers.is_empty());
        assert_eq!(
            loaded.proto.element_chunk_order,
            vec![ProtoElementChunk::Animation]
        );
        let mut with_transition: serde_json::Value = serde_json::from_slice(include_bytes!(
            "../../robin_engine/tests/fixtures/asset-appearance-only.level.json"
        ))
        .unwrap();
        with_transition["asset_geometry"]["animations"] = serde_json::json!([animation]);
        let mixed = LoadedLevel::hackable_from_json(&serde_json::to_vec(&with_transition).unwrap())
            .unwrap();
        assert!(!mixed.proto.patches.is_empty());
        assert_eq!(
            mixed.proto.element_chunk_order,
            vec![ProtoElementChunk::Patch, ProtoElementChunk::Animation]
        );
        for field in ["frame_profile_name", "profile_name"] {
            let mut invalid = descriptor.clone();
            invalid["asset_geometry"]["animations"][0]["sprite"][field] = " ".into();
            assert!(
                LoadedLevel::hackable_from_json(&serde_json::to_vec(&invalid).unwrap())
                    .unwrap_err()
                    .contains("requires a sprite file and profile")
            );
        }
        descriptor["asset_geometry"]
            .as_object_mut()
            .unwrap()
            .remove("animations");
        let empty =
            LoadedLevel::hackable_from_json(&serde_json::to_vec(&descriptor).unwrap()).unwrap();
        assert!(empty.proto.animations.is_empty());
        assert!(empty.proto.element_chunk_order.is_empty());
    }

    #[test]
    fn compiled_prepared_approaches_are_limited_to_high_wall_doors() {
        let original: serde_json::Value = serde_json::from_slice(include_bytes!(
            "../../robin_engine/tests/fixtures/asset-lift.level.json"
        ))
        .unwrap();
        for lift_type in [1, 2, 3] {
            for door_type in [4, 5, 6] {
                let mut descriptor = original.clone();
                let lift = &mut descriptor["asset_geometry"]["lifts"][0];
                lift["lift_type"] = lift_type.into();
                lift["doors"][1]["door_type"] = door_type.into();
                lift["doors"][1]["approach_prepared"] = true.into();
                let result =
                    LoadedLevel::hackable_from_json(&serde_json::to_vec(&descriptor).unwrap());
                assert_eq!(
                    result.is_ok(),
                    lift_type == 3 && door_type != 5,
                    "lift {lift_type}, door {door_type}: {:?}",
                    result.err()
                );
            }
        }
    }

    #[test]
    fn compiled_passage_world_endpoints_preserve_and_validate_projected_identity() {
        let mut descriptor: serde_json::Value = serde_json::from_slice(include_bytes!(
            "../../robin_engine/tests/fixtures/asset-terrain-passage.level.json"
        ))
        .unwrap();
        let door = &mut descriptor["asset_geometry"]["doors"][0];
        let point = |key: &str| {
            let screen = &door[key];
            [
                screen[0].as_f64().unwrap() + 0.25,
                screen[1].as_f64().unwrap() + 100.125,
                100.0,
            ]
        };
        let endpoints = serde_json::json!({"inside": point("point_in"), "middle": point("point_mid"), "outside": point("point_out")});
        door["world_endpoints"] = endpoints.clone();
        let loaded =
            LoadedLevel::hackable_from_json(&serde_json::to_vec(&descriptor).unwrap()).unwrap();
        let doors = loaded
            .proto
            .buildings
            .iter()
            .find_map(|entry| match entry {
                RawBuildingEntry::StandaloneDoors { doors } => Some(doors),
                _ => None,
            })
            .unwrap();
        assert_eq!(
            serde_json::to_value(doors[0].world_endpoints.as_ref().unwrap()).unwrap(),
            endpoints
        );
        descriptor["asset_geometry"]["doors"][0]["world_endpoints"]["inside"][0] = (-1000).into();
        assert!(
            LoadedLevel::hackable_from_json(&serde_json::to_vec(&descriptor).unwrap())
                .unwrap_err()
                .contains("projected identity")
        );
    }

    #[test]
    fn compiled_elevation_lines_preserve_receiver_boundaries_and_validate_references() {
        let mut descriptor: serde_json::Value = serde_json::from_slice(include_bytes!(
            "../../robin_engine/tests/fixtures/asset-multi-plane-region.level.json"
        ))
        .unwrap();
        let lines = serde_json::json!([
            {"point_a":[400,300],"point_b":[400,400],"layer":0,"right_obstacle_index":0,"left_obstacle_index":1},
            {"point_a":[410,300],"point_b":[410,400],"layer":0,"right_obstacle_index":0,"left_obstacle_index":65535}
        ]);
        descriptor["asset_geometry"]["elevation_lines"] = lines.clone();
        let loaded =
            LoadedLevel::hackable_from_json(&serde_json::to_vec(&descriptor).unwrap()).unwrap();
        assert_eq!(
            serde_json::to_value(&loaded.proto.elevation_lines).unwrap(),
            lines
        );
        for (field, value) in [
            ("point_b", serde_json::json!([400, 300])),
            ("point_a", serde_json::json!([400.5, 300])),
            ("point_a", serde_json::json!([null, 300])),
            ("layer", serde_json::json!(1)),
            ("layer", serde_json::json!(65535)),
            ("left_obstacle_index", serde_json::json!(0)),
            ("right_obstacle_index", serde_json::json!(65534)),
            (
                "precise_points",
                serde_json::json!([[400.25, 300.0], [400.25, 300.0]]),
            ),
            (
                "precise_points",
                serde_json::json!([[400.25, 300.0], [40000.0, 400.0]]),
            ),
        ] {
            let mut invalid = descriptor.clone();
            invalid["asset_geometry"]["elevation_lines"][0][field] = value;
            assert!(
                LoadedLevel::hackable_from_json(&serde_json::to_vec(&invalid).unwrap()).is_err(),
                "accepted invalid {field}"
            );
        }
        let mut fractional = descriptor.clone();
        let line = &mut fractional["asset_geometry"]["elevation_lines"][0];
        line["point_a"] = serde_json::json!([400, 300]);
        line["point_b"] = serde_json::json!([400, 300]);
        line["precise_points"] = serde_json::json!([[400.125, 300.0], [400.375, 300.0]]);
        let loaded =
            LoadedLevel::hackable_from_json(&serde_json::to_vec(&fractional).unwrap()).unwrap();
        assert_eq!(
            loaded.proto.elevation_lines[0].map_endpoints(),
            [[400.125, 300.], [400.375, 300.]]
        );
        descriptor["asset_geometry"]["sight_obstacles"][0]["projection_area"] =
            serde_json::Value::Null;
        assert!(
            LoadedLevel::hackable_from_json(&serde_json::to_vec(&descriptor).unwrap())
                .unwrap_err()
                .contains("invalid receiving obstacle")
        );
    }

    #[test]
    fn authored_mission_spawns_use_navigation_areas_and_beam_me_slots() {
        let mut descriptor: serde_json::Value = serde_json::from_slice(include_bytes!(
            "../../robin_engine/tests/fixtures/asset-multi-plane-region.level.json"
        ))
        .unwrap();
        let ground = descriptor["asset_geometry"]["motion_data"]["layers"][0].clone();
        descriptor["asset_geometry"]["motion_data"]["layers"] =
            serde_json::json!([ground, ground, []]);
        let motion: RawMotionData =
            serde_json::from_value(descriptor["asset_geometry"]["motion_data"].clone()).unwrap();
        let mut sector = 0u16;
        let mut elevated = None;
        for (layer, areas) in motion.layers.iter().enumerate() {
            for area in areas {
                if layer > 0 && !area.is_lift {
                    elevated = Some((sector, layer as u16, area.polygon.points[0]));
                }
                sector += 1 + area.obstacles.len() as u16;
            }
        }
        let (sector, layer, point) = elevated.expect("fixture has elevated receiving area");
        let mut receiving = descriptor["asset_geometry"]["sight_obstacles"][0].clone();
        receiving["projection_area"] = serde_json::json!([sector, layer]);
        let receivers = descriptor["asset_geometry"]["sight_obstacles"]
            .as_array_mut()
            .unwrap();
        let receiver = receivers.len();
        receivers.push(receiving);
        descriptor["spawn_points"] = serde_json::json!([
            {"position":point,"profile":0,"direction":4,"sector":sector,"layer":layer,"projection_area":receiver},
            {"position":point,"profile":3,"direction":8,"sector":sector,"layer":layer,"projection_area":receiver}
        ]);
        descriptor["soldiers"] = serde_json::json!([
            {"position":point,"profile":2,"allegiance":1,"sector":sector,"layer":layer,"projection_area":receiver}
        ]);
        let level =
            LoadedLevel::hackable_from_json(&serde_json::to_vec(&descriptor).unwrap()).unwrap();
        assert!(level.mission.authored_spawn_roster);
        assert!(level.mission.pcs_to_rescue.is_empty());
        assert_eq!(level.mission.beam_mes.len(), 2);
        for (index, spawn) in level.mission.beam_mes.iter().enumerate() {
            assert_eq!((spawn.sector, spawn.layer), (sector, layer));
            assert_eq!(spawn.index, index as u16);
            assert_eq!(spawn.required_pc, 0);
        }
        assert_eq!(level.mission.beam_mes[1].profile_override, Some(3));
        assert_eq!(level.mission.beam_mes[1].direction, 8);
        assert_eq!(level.mission.beam_mes[1].projection_area, receiver as u16);
        assert_eq!(level.mission.soldiers[0].obstacle_index, receiver as u16);
        assert_eq!(
            (
                level.mission.soldiers[0].sector,
                level.mission.soldiers[0].layer
            ),
            (sector, layer)
        );
        descriptor["spawn_points"][0]["projection_area"] = serde_json::json!(0);
        assert!(
            LoadedLevel::hackable_from_json(&serde_json::to_vec(&descriptor).unwrap())
                .unwrap_err()
                .contains("invalid projection area")
        );
        descriptor["spawn_points"][0]["projection_area"] = serde_json::json!(receiver);
        descriptor["spawn_points"][0]["sector"] = serde_json::json!(65535);
        assert!(
            LoadedLevel::hackable_from_json(&serde_json::to_vec(&descriptor).unwrap())
                .unwrap_err()
                .contains("spawn_points[0]")
        );
        descriptor["spawn_points"] = serde_json::json!([]);
        descriptor["soldiers"][0]["layer"] = serde_json::json!(65535);
        assert!(
            LoadedLevel::hackable_from_json(&serde_json::to_vec(&descriptor).unwrap())
                .unwrap_err()
                .contains("soldiers[0]")
        );
    }

    #[test]
    fn canonical_spawn_points_override_legacy_inputs_and_serialize_without_them() {
        let bytes = br#"{
            "map_filename":"Mission", "spawn":[10,10],
            "walkable_polygon":[[0,0],[100,0],[100,100],[0,100]],
            "spawn_points":[{"position":[10,10],"profile":0}]
        }"#;
        let descriptor: HackableLevelDescriptor = serde_json::from_slice(bytes).unwrap();
        let serialized = serde_json::to_value(descriptor).unwrap();
        assert!(serialized.get("spawn").is_none());
        assert!(serialized.get("spawn_player").is_none());
        assert_eq!(serialized["spawn_points"][0]["profile"], 0);
        let loaded = LoadedLevel::hackable_from_json(bytes).unwrap();
        assert_eq!(loaded.mission.beam_mes.len(), 1);
        assert_eq!(loaded.mission.beam_mes[0].profile_override, Some(0));
        let mut empty = serialized;
        empty["spawn_points"] = serde_json::json!([]);
        empty["spawn_player"] = serde_json::json!(true);
        empty["spawn"] = serde_json::json!([20, 20]);
        assert!(
            LoadedLevel::hackable_from_json(&serde_json::to_vec(&empty).unwrap())
                .unwrap()
                .mission
                .beam_mes
                .is_empty()
        );
    }

    #[test]
    fn legacy_spawn_reads_as_a_canonical_campaign_slot() {
        let mut legacy = serde_json::json!({
            "map_filename":"Mission", "spawn":[10,20],
            "walkable_polygon":[[0,0],[100,0],[100,100],[0,100]]
        });
        let descriptor: HackableLevelDescriptor = serde_json::from_value(legacy.clone()).unwrap();
        assert_eq!(descriptor.spawn_points.len(), 1);
        assert_eq!(descriptor.spawn_points[0].profile, None);
        let canonical = serde_json::to_vec(&descriptor).unwrap();
        let loaded = LoadedLevel::hackable_from_json(&canonical).unwrap();
        assert!(!loaded.mission.authored_spawn_roster);
        assert_eq!(loaded.mission.beam_mes[0].position, MapPoint::new(10., 20.));
        assert_eq!(loaded.mission.beam_mes[0].profile_override, None);
        legacy["spawn_player"] = serde_json::json!(false);
        assert!(
            LoadedLevel::hackable_from_json(&serde_json::to_vec(&legacy).unwrap())
                .unwrap()
                .mission
                .beam_mes
                .is_empty()
        );
    }

    #[test]
    fn hackable_descriptor_expands_to_playable_level() {
        let level = LoadedLevel::hackable_from_json(
            br#"{
                "title": "Test Castle",
                "map_filename": "TestMap",
                "spawn": [50, 60],
                "walkable_polygon": [[0, 0], [100, 0], [100, 100], [0, 100]],
                "volumes": [
                    {
                        "name": "keep",
                        "footprint": [[20, 20], [40, 20], [40, 40], [20, 40]],
                        "z_bottom": 0.0,
                        "z_top": 300.0,
                        "motion_blocking": true,
                        "opaque": true
                    }
                ]
            }"#,
        )
        .expect("hackable descriptor");
        let motion = level.proto.motion_data.expect("hackable motion data");
        assert_eq!(motion.layers.len(), 2);
        assert_eq!(motion.layers[0].len(), 1);
        assert!(motion.layers[0][0].polygon.points.len() >= 3);
        assert_eq!(level.mission.header.map_filename, "TestMap");
        assert_eq!(level.mission.beam_mes.len(), 1);
        assert_eq!(level.mission.beam_mes[0].sector, 0);
        assert_eq!(level.mission.beam_mes[0].layer, 0);
        assert!(!motion.layers[0][0].obstacles.is_empty());
        assert!(!level.proto.sight_obstacles.is_empty());
        assert!(level.proto.masks.is_empty());
    }

    #[test]
    fn hackable_descriptor_rejects_degenerate_geometry() {
        let error = LoadedLevel::hackable_from_json(
            br#"{
                "map_filename": "TestMap",
                "spawn": [0, 0],
                "walkable_polygon": [[0, 0], [100, 0]]
            }"#,
        )
        .expect_err("two-point walkable polygon must be rejected");
        assert!(error.contains("walkable_polygon"));
    }

    #[test]
    fn hackable_descriptor_compiles_timed_and_ambience_authoring() {
        let level = LoadedLevel::hackable_from_json(
            br#"{
                "map_filename": "TestMap",
                "spawn": [0, 0],
                "walkable_polygon": [[0, 0], [100, 0], [0, 100]],
                "timed_mission": {
                    "limit_seconds": 90,
                    "warning_seconds": 15,
                    "countdown": "final_only"
                },
                "ambience_schedule": [
                    {"at_seconds": 10, "ambiance": "night", "transition_seconds": 4},
                    {"at_seconds": 30, "ambiance": "fog"}
                ]
            }"#,
        )
        .expect("timed descriptor");
        let timer = level.mission.timed_mission.expect("timer");
        assert_eq!(timer.limit_seconds, 90);
        assert_eq!(
            timer.countdown,
            robin_engine_types::mission_environment::MissionCountdownMode::FinalOnly
        );
        assert_eq!(level.mission.ambience_schedule.len(), 2);
        assert_eq!(
            level.mission.ambience_schedule[0].ambiance,
            robin_engine_types::mission_environment::Ambiance::Night
        );
    }

    #[test]
    fn hackable_descriptor_rejects_invalid_runtime_feature_rules() {
        let common = |features: &str| {
            format!(
                r#"{{
                    "map_filename": "TestMap",
                    "spawn": [0, 0],
                    "walkable_polygon": [[0, 0], [100, 0], [0, 100]],
                    {features}
                }}"#
            )
        };
        let zero = LoadedLevel::hackable_from_json(
            common(r#""timed_mission":{"limit_seconds":0}"#).as_bytes(),
        )
        .expect_err("zero timer");
        assert!(zero.contains("greater than zero"));
        let unordered = LoadedLevel::hackable_from_json(
            common(
                r#""ambience_schedule":[
                    {"at_seconds":10,"ambiance":"night"},
                    {"at_seconds":10,"ambiance":"day"}
                ]"#,
            )
            .as_bytes(),
        )
        .expect_err("duplicate cue time");
        assert!(unordered.contains("strictly ordered"));
    }

    #[test]
    fn bundled_multi_team_missions_parse_and_cover_requested_rosters() {
        let repo = std::path::Path::new(env!("CARGO_MANIFEST_DIR")).join("../..");
        let cases = [
            ("MultiTeamThreeWay", 3, 0),
            ("MultiTeamTenWay", 10, 0),
            ("MultiTeamFourArmies", 48, 0),
            ("MultiTeamFourGrades", 48, 0),
            ("MultiTeamAllPcsCircle", 0, 10),
            ("MultiTeamArrowCrossfire", 32, 0),
            ("MultiTeamTwentyRobins", 20, 20),
            ("MultiTeamChampionsRetinues", 16, 4),
            ("MultiTeamAllVariantsWheel", 68, 0),
            ("MultiTeamRobinVsLittleJohn", 0, 2),
        ];
        for (mission, soldiers, pcs) in cases {
            let path = repo
                .join("mods")
                .join("multi-team-demos")
                .join("Data/Levels")
                .join(format!("{mission}.level.json"));
            let bytes = fs::read(&path)
                .unwrap_or_else(|error| panic!("failed to read {}: {error}", path.display()));
            let level = LoadedLevel::hackable_from_json(&bytes)
                .unwrap_or_else(|error| panic!("failed to parse {}: {error}", path.display()));
            assert_ne!(level.mission.header.map_filename, "Dover", "{mission}");
            assert_eq!(level.mission.soldiers.len(), soldiers, "{mission}");
            assert_eq!(level.mission.pcs_to_rescue.len(), pcs, "{mission}");
            assert!(
                level
                    .mission
                    .pcs_to_rescue
                    .iter()
                    .all(|pc| pc.decision_policy != DecisionPolicy::EnemyAi
                        || pc.ai_profile.is_some()),
                "{mission} enemy-AI heroes must select an AI behavior profile"
            );
            assert!(
                level
                    .mission
                    .soldiers
                    .iter()
                    .all(|soldier| soldier.revealed),
                "{mission} must reveal its complete test roster"
            );
        }
        let duel_path =
            repo.join("mods/multi-team-demos/Data/Levels/MultiTeamRobinVsLittleJohn.level.json");
        let duel = LoadedLevel::hackable_from_json(&fs::read(duel_path).unwrap()).unwrap();
        assert!(
            duel.mission
                .pcs_to_rescue
                .iter()
                .all(|pc| pc.decision_policy == DecisionPolicy::EnemyAi)
        );
        assert!(
            duel.mission
                .pcs_to_rescue
                .iter()
                .all(|pc| pc.combat_stance == CombatStance::Aggressive)
        );
        assert_eq!(duel.mission.pcs_to_rescue[0].profile_index, 0);
        assert_eq!(duel.mission.pcs_to_rescue[1].profile_index, 2);

        let pc_circle_path =
            repo.join("mods/multi-team-demos/Data/Levels/MultiTeamAllPcsCircle.level.json");
        let pc_circle =
            LoadedLevel::hackable_from_json(&fs::read(pc_circle_path).unwrap()).unwrap();
        assert!(
            pc_circle
                .mission
                .pcs_to_rescue
                .iter()
                .all(|pc| pc.decision_policy == DecisionPolicy::EnemyAi
                    && pc.combat_stance == CombatStance::Aggressive
                    && pc.ai_profile.as_deref() == Some("soldier_b04"))
        );
        let pc_profiles: std::collections::BTreeSet<_> = pc_circle
            .mission
            .pcs_to_rescue
            .iter()
            .map(|pc| pc.profile_index)
            .collect();
        let pc_allegiances: std::collections::BTreeSet<_> = pc_circle
            .mission
            .pcs_to_rescue
            .iter()
            .map(|pc| pc.allegiance)
            .collect();
        assert_eq!(pc_profiles, (0..10).collect());
        assert_eq!(pc_allegiances.len(), 10);

        let robins_path =
            repo.join("mods/multi-team-demos/Data/Levels/MultiTeamTwentyRobins.level.json");
        let robins = LoadedLevel::hackable_from_json(&fs::read(robins_path).unwrap()).unwrap();
        assert!(robins.mission.soldiers.iter().all(|soldier| {
            soldier.allegiance == Some(3) && soldier.profile_id.as_deref() == Some("soldier_b04")
        }));
        assert!(robins.mission.pcs_to_rescue.iter().all(|pc| {
            pc.allegiance == Some(2)
                && matches!(pc.profile_index, 0 | 1)
                && pc.decision_policy == DecisionPolicy::EnemyAi
                && pc.combat_stance == CombatStance::Aggressive
                && pc.ai_profile.as_deref() == Some("soldier_b04")
        }));
        assert_eq!(
            robins
                .mission
                .pcs_to_rescue
                .iter()
                .filter(|pc| pc.profile_index == 0)
                .count(),
            10
        );
        assert_eq!(
            robins
                .mission
                .pcs_to_rescue
                .iter()
                .filter(|pc| pc.profile_index == 1)
                .count(),
            10
        );

        let armies_path =
            repo.join("mods/multi-team-demos/Data/Levels/MultiTeamFourArmies.level.json");
        let armies = LoadedLevel::hackable_from_json(&fs::read(armies_path).unwrap()).unwrap();
        assert_eq!(armies.mission.header.map_filename, "OpenBattlefield");
        // Packaged terrain is JPEG XL; the optional .map.png is an editor override.
        for asset in ["OpenBattlefield.map", "OpenBattlefield.min.png"] {
            assert!(
                repo.join("mods/multi-team-demos/Data/Levels/Day")
                    .join(asset)
                    .is_file(),
                "missing generated battlefield asset {asset}"
            );
        }
        for allegiance in 2..=5 {
            let faction: Vec<_> = armies
                .mission
                .soldiers
                .iter()
                .filter(|soldier| soldier.allegiance == Some(allegiance))
                .collect();
            assert_eq!(faction.len(), 12, "allegiance {allegiance}");
            for profile_prefix in ["guard_a", "soldier_a", "archer", "officier_b"] {
                assert_eq!(
                    faction
                        .iter()
                        .filter(|soldier| {
                            soldier
                                .profile_id
                                .as_deref()
                                .is_some_and(|profile| profile.starts_with(profile_prefix))
                        })
                        .count(),
                    3,
                    "allegiance {allegiance}, profile family {profile_prefix}"
                );
            }
        }

        let grades_path =
            repo.join("mods/multi-team-demos/Data/Levels/MultiTeamFourGrades.level.json");
        let grades = LoadedLevel::hackable_from_json(&fs::read(grades_path).unwrap()).unwrap();
        assert_eq!(grades.mission.header.map_filename, "OpenBattlefield");
        for asset in ["OpenBattlefield.map", "OpenBattlefield.min.png"] {
            assert!(
                repo.join("mods/multi-team-demos/Data/Levels/Day")
                    .join(asset)
                    .is_file(),
                "missing generated battlefield asset {asset}"
            );
        }
        for (allegiance, grade) in [(2, "01"), (3, "02"), (4, "03"), (5, "04")] {
            let faction: Vec<_> = grades
                .mission
                .soldiers
                .iter()
                .filter(|soldier| soldier.allegiance == Some(allegiance))
                .collect();
            assert_eq!(faction.len(), 12, "allegiance {allegiance}");
            for profile in [
                format!("guard_a{grade}"),
                format!("soldier_a{grade}"),
                format!("archer{grade}"),
                format!("officier_b{grade}"),
            ] {
                assert_eq!(
                    faction
                        .iter()
                        .filter(|soldier| soldier.profile_id.as_deref() == Some(profile.as_str()))
                        .count(),
                    3,
                    "allegiance {allegiance}, profile {profile}"
                );
            }
        }
    }

    /// Build a chunk: tag(4) + size(4) + version(4) + payload.
    /// Size = 4 (version) + payload.len().
    fn build_chunk(tag: &[u8; 4], version: u32, payload: &[u8]) -> Vec<u8> {
        let mut data = Vec::new();
        data.extend_from_slice(tag);
        let size = (payload.len() as u32) + 4; // includes version field
        data.extend_from_slice(&size.to_le_bytes());
        data.extend_from_slice(&version.to_le_bytes());
        data.extend_from_slice(payload);
        data
    }

    /// Build a serialized string: u16 len + bytes.
    fn build_string(s: &str) -> Vec<u8> {
        let mut data = Vec::new();
        data.extend_from_slice(&(s.len() as u16).to_le_bytes());
        data.extend_from_slice(s.as_bytes());
        data
    }

    fn write_temp_file(name: &str, data: &[u8]) -> (tempfile::TempDir, String) {
        let dir = tempfile::tempdir().unwrap();
        let path = dir.path().join(name);
        fs::write(&path, data).unwrap();
        let path_str = path.to_str().unwrap().to_string();
        (dir, path_str)
    }

    #[test]
    fn level_open_stages_preserve_missing_file_paths() {
        for format in [LevelFormat::Demo, LevelFormat::Fullgame] {
            let dir = tempfile::tempdir().unwrap();
            let directory = dir.path().to_str().unwrap();
            let files = crate::sbfile::SbFileSystem::new(std::sync::Arc::new(
                robin_util::asset_fs::AssetVfs::new(),
            ));
            let mut progress = Vec::new();
            let error = load_level_with_files(
                "mission",
                "proto",
                directory,
                &|_| false,
                &mut |value| progress.push(value),
                &files,
            )
            .unwrap_err();
            assert!(
                matches!(error, LevelError::FileNotFound(path) if path == format!("{directory}/proto.rhp"))
            );
            assert!(progress.is_empty());

            fs::write(
                dir.path().join("proto.rhp"),
                build_chunk(format.proto_tag(), format.file_version(), &[]),
            )
            .unwrap();
            let error = load_level_with_files(
                "mission",
                "proto",
                directory,
                &|_| false,
                &mut |value| progress.push(value),
                &files,
            )
            .unwrap_err();
            assert!(
                matches!(error, LevelError::FileNotFound(path) if path == format!("{directory}/mission.rhm"))
            );
            assert_eq!(progress, [1.0]);

            let mission_path = format!("{directory}/mission.rhm");
            let error = scan_mission_for_beam_mes_with_files(&mission_path, &files).unwrap_err();
            assert!(matches!(error, LevelError::FileNotFound(path) if path == mission_path));
        }
    }

    #[cfg(unix)]
    #[test]
    fn level_open_stages_preserve_contextual_read_failures() {
        use std::os::unix::fs::symlink;

        let assert_open_error = |error: LevelError, expected_path: &str| {
            let LevelError::Legacy(error) = error else {
                panic!("expected contextual open failure, got {error:?}");
            };
            assert_eq!(error.path, expected_path);
            assert_eq!(error.offset, 0);
            assert_eq!(error.field, "open");
            assert!(matches!(
                error.kind,
                crate::legacy_io::LegacyIoErrorKind::SbFile(crate::sbfile::SbFileError::Read(_))
            ));
        };
        for failed_file in ["proto.rhp", "mission.rhm"] {
            let dir = tempfile::tempdir().unwrap();
            let directory = dir.path().to_str().unwrap();
            let files = crate::sbfile::SbFileSystem::new(std::sync::Arc::new(
                robin_util::asset_fs::AssetVfs::new(),
            ));
            if failed_file == "mission.rhm" {
                let format = LevelFormat::Demo;
                fs::write(
                    dir.path().join("proto.rhp"),
                    build_chunk(format.proto_tag(), format.file_version(), &[]),
                )
                .unwrap();
            }
            symlink(failed_file, dir.path().join(failed_file)).unwrap();
            let mut progress = Vec::new();
            let error = load_level_with_files(
                "mission",
                "proto",
                directory,
                &|_| false,
                &mut |value| progress.push(value),
                &files,
            )
            .unwrap_err();
            assert_open_error(error, &format!("{directory}/{failed_file}"));
            assert_eq!(progress.len(), usize::from(failed_file == "mission.rhm"));

            if failed_file == "mission.rhm" {
                let path = format!("{directory}/mission.rhm");
                assert_open_error(
                    scan_mission_for_beam_mes_with_files(&path, &files).unwrap_err(),
                    &path,
                );
            }
        }
    }

    #[test]
    fn animal_chunks_accept_only_empty_headers() {
        for format in [LevelFormat::Demo, LevelFormat::Fullgame] {
            let read = |count: u16| {
                let bytes = build_chunk(
                    format.animal_tag(),
                    format.animal_ver(),
                    &count.to_le_bytes(),
                );
                let mut reader = ChunkReader::new(SbFile::from_owned_bytes(bytes, "animals.rhm"));
                read_animals(&mut reader, format)
            };
            read(0).unwrap();
            assert!(matches!(
                read(2),
                Err(LevelError::UnsupportedAnimalChunk(2))
            ));
        }
    }

    #[test]
    fn chunk_reader_start_end() {
        // Build a simple chunk: tag="TEST", version=1, payload=4 bytes (u32)
        let payload = 42u32.to_le_bytes();
        let data = build_chunk(b"TEST", 1, &payload);
        let (_dir, path) = write_temp_file("chunk.bin", &data);

        let file = SbFile::open(&path).unwrap();
        let mut reader = ChunkReader::new(file);

        reader.chunk_start(b"TEST", 1).unwrap();
        let val = reader.read_u32().unwrap();
        assert_eq!(val, 42);
        reader.chunk_end().unwrap();
    }

    #[test]
    fn truncated_chunks_preserve_typed_path_offset_and_field_errors() {
        for (bytes, expected_offset, expected_field) in [
            (b"TE".to_vec(), 0, "chunk tag"),
            (b"TEST".to_vec(), 4, "chunk size"),
            (
                [b"TEST".as_slice(), &4u32.to_le_bytes()].concat(),
                8,
                "chunk version",
            ),
        ] {
            let mut reader = ChunkReader::new(SbFile::from_owned_bytes(bytes, "broken.rhm"));
            let LevelError::Legacy(error) = reader.chunk_start(b"TEST", 1).unwrap_err() else {
                panic!("expected contextual legacy reader error");
            };
            assert_eq!(error.path, "broken.rhm");
            assert_eq!(error.offset, expected_offset);
            assert_eq!(error.field, expected_field);
        }
    }

    #[test]
    #[ignore = "requires original demo data via ROBINHOOD_DATA_DIR"]
    fn chunk_reader_loads_original_demo_proto_level() {
        let datadir =
            std::env::var("ROBINHOOD_DATA_DIR").expect("set ROBINHOOD_DATA_DIR to demo data");
        let path = std::path::Path::new(&datadir).join("DATA/Levels/leicester.rhp");
        let bytes = fs::read(&path).unwrap();
        let mut reader = ChunkReader::new(SbFile::from_owned_bytes(bytes, path.to_str().unwrap()));
        let format = LevelFormat::detect(&reader.peek_next_chunk().unwrap()).unwrap();
        load_proto_level(&mut reader, format).unwrap();
        assert!(reader.chunk_stack.is_empty());
        assert!(reader.at_end_of_chunk());
    }

    #[test]
    fn chunk_reader_rejects_invalid_sizes_on_open_and_skip() {
        for size in [0, 1, 3, 5, u32::MAX] {
            let mut bytes = build_chunk(b"TEST", 1, &[]);
            bytes[4..8].copy_from_slice(&size.to_le_bytes());
            for skip in [false, true] {
                let mut reader =
                    ChunkReader::new(SbFile::from_owned_bytes(bytes.clone(), "size.rhm"));
                let result = if skip {
                    reader.skip_chunk()
                } else {
                    reader.chunk_start(b"TEST", 1)
                };
                assert!(
                    matches!(result, Err(LevelError::Legacy(_))),
                    "size={size}, skip={skip}"
                );
                assert!(reader.chunk_stack.is_empty());
                assert!(reader.file.tell() <= bytes.len() as u64);
            }
        }
    }

    #[test]
    fn chunk_reader_rejects_child_payload_beyond_parent_even_when_file_has_bytes() {
        let mut child = build_chunk(b"CHLD", 1, &[]);
        child[4..8].copy_from_slice(&8u32.to_le_bytes());
        let mut bytes = build_chunk(b"ROOT", 1, &child);
        bytes.extend_from_slice(&[0; 4]);
        for skip in [false, true] {
            let mut reader =
                ChunkReader::new(SbFile::from_owned_bytes(bytes.clone(), "nested.rhm"));
            reader.chunk_start(b"ROOT", 1).unwrap();
            let result = if skip {
                reader.skip_chunk()
            } else {
                reader.chunk_start(b"CHLD", 1)
            };
            assert!(matches!(result, Err(LevelError::Legacy(_))));
            assert_eq!(reader.chunk_stack.len(), 1);
        }
    }

    #[test]
    fn chunk_reader_rejects_child_headers_crossing_parent() {
        for length in [0, 2, 4, 6, 8, 10] {
            let child = build_chunk(b"CHLD", 1, &[]);
            let mut bytes = build_chunk(b"ROOT", 1, &child[..length]);
            bytes.extend_from_slice(&child[length..]);
            let mut reader = ChunkReader::new(SbFile::from_owned_bytes(bytes, "header.rhm"));
            reader.chunk_start(b"ROOT", 1).unwrap();
            assert!(
                reader.chunk_start(b"CHLD", 1).is_err(),
                "header length={length}"
            );
            assert!(reader.file.tell() <= 12 + length as u64);
        }
    }

    #[test]
    fn chunk_reader_payload_reads_do_not_consume_sibling_bytes() {
        let mut bytes = build_chunk(b"TEST", 1, &[]);
        bytes.extend_from_slice(&[0; 32]);
        let mut reader = ChunkReader::new(SbFile::from_owned_bytes(bytes, "payload.rhm"));
        reader.chunk_start(b"TEST", 1).unwrap();
        assert!(reader.read_u8().is_err());
        assert!(reader.read_bool().is_err());
        assert!(reader.read_i16().is_err());
        assert!(reader.read_u16().is_err());
        assert!(reader.read_u32().is_err());
        assert!(reader.read_i32().is_err());
        assert!(reader.read_f32().is_err());
        assert!(reader.read_string().is_err());
        assert!(reader.read_bytes(usize::MAX).is_err());
        assert!(reader.peek_next_chunk().is_err());
        assert_eq!(reader.file.tell(), 12);
        assert_eq!(reader.remaining_in_chunk(), 0);
        reader.chunk_end().unwrap();
    }

    #[test]
    fn chunk_reader_string_payload_cannot_cross_boundary() {
        let mut bytes = build_chunk(b"TEST", 1, &100u16.to_le_bytes());
        bytes.extend_from_slice(&[b'a'; 100]);
        let mut reader = ChunkReader::new(SbFile::from_owned_bytes(bytes, "string.rhm"));
        reader.chunk_start(b"TEST", 1).unwrap();
        let LevelError::Legacy(error) = reader.read_string().unwrap_err() else {
            panic!("expected contextual boundary error");
        };
        assert_eq!(error.field, "chunk payload string.bytes");
        assert_eq!(reader.file.tell(), 14);
    }

    #[test]
    fn chunk_reader_underread_keeps_chunk_open() {
        let bytes = build_chunk(b"TEST", 1, &42u32.to_le_bytes());
        let mut reader = ChunkReader::new(SbFile::from_owned_bytes(bytes, "underread.rhm"));
        reader.chunk_start(b"TEST", 1).unwrap();
        assert!(matches!(
            reader.chunk_end(),
            Err(LevelError::ChunkSizeMismatch {
                consumed: 4,
                expected: 8,
                ..
            })
        ));
        assert_eq!(reader.read_u32().unwrap(), 42);
        reader.chunk_end().unwrap();
    }

    #[test]
    fn chunk_reader_tag_mismatch() {
        let data = build_chunk(b"AAAA", 1, &[]);
        let (_dir, path) = write_temp_file("mismatch.bin", &data);

        let file = SbFile::open(&path).unwrap();
        let mut reader = ChunkReader::new(file);

        let err = reader.chunk_start(b"BBBB", 1).unwrap_err();
        assert!(matches!(err, LevelError::ChunkTagMismatch { .. }));
    }

    #[test]
    fn chunk_reader_version_mismatch() {
        let data = build_chunk(b"TEST", 5, &[]);
        let (_dir, path) = write_temp_file("vermis.bin", &data);

        let file = SbFile::open(&path).unwrap();
        let mut reader = ChunkReader::new(file);

        let err = reader.chunk_start(b"TEST", 3).unwrap_err();
        assert!(matches!(err, LevelError::ChunkVersionMismatch { .. }));
    }

    #[test]
    fn chunk_reader_peek_and_skip() {
        // Two sequential chunks
        let chunk1 = build_chunk(b"AAA1", 1, &99u32.to_le_bytes());
        let chunk2 = build_chunk(b"BBB2", 2, &77u32.to_le_bytes());
        let mut data = Vec::new();
        data.extend_from_slice(&chunk1);
        data.extend_from_slice(&chunk2);

        // Wrap in outer chunk
        let outer = build_chunk(b"ROOT", 1, &data);
        let (_dir, path) = write_temp_file("peek.bin", &outer);

        let file = SbFile::open(&path).unwrap();
        let mut reader = ChunkReader::new(file);

        reader.chunk_start(b"ROOT", 1).unwrap();

        // Peek first chunk
        let tag = reader.peek_next_chunk().unwrap();
        assert_eq!(&tag, b"AAA1");

        // Skip it
        reader.skip_chunk().unwrap();

        // Peek second chunk
        let tag = reader.peek_next_chunk().unwrap();
        assert_eq!(&tag, b"BBB2");

        // Read it properly
        reader.chunk_start(b"BBB2", 2).unwrap();
        assert_eq!(reader.read_u32().unwrap(), 77);
        reader.chunk_end().unwrap();

        assert!(reader.at_end_of_chunk());
        reader.chunk_end().unwrap();
    }

    #[test]
    fn proto_element_chunk_order_is_preserved() {
        let format = LevelFormat::Demo;
        let empty_count = 0u16.to_le_bytes();

        for expected in [
            vec![ProtoElementChunk::Animation, ProtoElementChunk::Patch],
            vec![ProtoElementChunk::Patch, ProtoElementChunk::Animation],
        ] {
            let mut payload = Vec::new();
            for chunk in &expected {
                let (tag, version) = match chunk {
                    ProtoElementChunk::Animation => {
                        (format.animation_tag(), format.animation_ver())
                    }
                    ProtoElementChunk::Patch => (format.patch_tag(), format.patch_ver()),
                };
                payload.extend_from_slice(&build_chunk(tag, version, &empty_count));
            }

            let proto = build_chunk(format.proto_tag(), format.file_version(), &payload);
            let (_dir, path) = write_temp_file("proto-order.rhp", &proto);
            let file = SbFile::open(&path).unwrap();
            let mut reader = ChunkReader::new(file);

            let loaded = load_proto_level(&mut reader, format).unwrap();
            assert_eq!(loaded.element_chunk_order, expected);
        }
    }

    #[test]
    fn parse_mission_header() {
        let format = LevelFormat::Demo;

        // Build header chunk payload: crc(4) + ambiance(4) + string + profile_id(4)
        let mut payload = Vec::new();
        payload.extend_from_slice(&0xDEAD_BEEFu32.to_le_bytes()); // CRC
        payload.extend_from_slice(&2u32.to_le_bytes()); // ambiance = NIGHT
        payload.extend_from_slice(&build_string("testmap")); // map filename
        payload.extend_from_slice(&7u32.to_le_bytes()); // profile ID

        let header_chunk = build_chunk(format.header_tag(), format.header_ver(), &payload);

        // Wrap in outer mission chunk
        let outer = build_chunk(format.mission_tag(), format.file_version(), &header_chunk);
        let (_dir, path) = write_temp_file("mission.bin", &outer);

        let file = SbFile::open(&path).unwrap();
        let mut reader = ChunkReader::new(file);

        let mission = load_mission(&mut reader, format, &|_| false).unwrap();

        assert_eq!(mission.header.control_crc, 0xDEAD_BEEF);
        assert_eq!(mission.header.ambiance, 2);
        assert_eq!(mission.header.map_filename, "testmap");
        assert_eq!(mission.header.mission_profile_id, 7);
    }

    #[test]
    fn parse_soldiers() {
        let format = LevelFormat::Demo;

        // Build one soldier's binary data
        let mut soldier_data = Vec::new();
        soldier_data.extend_from_slice(&100u16.to_le_bytes()); // pos_x
        soldier_data.extend_from_slice(&200u16.to_le_bytes()); // pos_y
        soldier_data.extend_from_slice(&4u32.to_le_bytes()); // direction
        soldier_data.extend_from_slice(&1u32.to_le_bytes()); // action
        soldier_data.extend_from_slice(&0xFFFFu16.to_le_bytes()); // obstacle (none)
        soldier_data.extend_from_slice(&5u16.to_le_bytes()); // sector
        soldier_data.extend_from_slice(&0u16.to_le_bytes()); // layer
        soldier_data.extend_from_slice(&0u32.to_le_bytes()); // material
        soldier_data.extend_from_slice(&3u32.to_le_bytes()); // profile
        soldier_data.push(0); // tower_guard = false
        soldier_data.extend_from_slice(&1u32.to_le_bytes()); // company
        soldier_data.extend_from_slice(&0u32.to_le_bytes()); // drunk_level
        soldier_data.extend_from_slice(&50u32.to_le_bytes()); // money
        soldier_data.extend_from_slice(&0u16.to_le_bytes()); // 0 subordinates
        soldier_data.extend_from_slice(&10u16.to_le_bytes()); // path_id
        soldier_data.extend_from_slice(&11u16.to_le_bytes()); // alert_path_id
        soldier_data.push(0); // script_bound = false

        // Wrap: count(2) + soldier data
        let mut elem_payload = Vec::new();
        elem_payload.extend_from_slice(&1u16.to_le_bytes()); // count = 1
        elem_payload.extend_from_slice(&soldier_data);

        let soldier_chunk = build_chunk(format.soldier_tag(), format.soldier_ver(), &elem_payload);

        // ELEM chunk: num_groups(2) + soldier sub-chunk
        let mut group_payload = Vec::new();
        group_payload.extend_from_slice(&1u16.to_le_bytes()); // 1 group
        group_payload.extend_from_slice(&soldier_chunk);

        let elem_chunk = build_chunk(format.element_tag(), format.element_ver(), &group_payload);

        // Header chunk
        let mut header_payload = Vec::new();
        header_payload.extend_from_slice(&0u32.to_le_bytes()); // CRC
        header_payload.extend_from_slice(&0u32.to_le_bytes()); // ambiance
        header_payload.extend_from_slice(&build_string("map"));
        header_payload.extend_from_slice(&0u32.to_le_bytes()); // profile ID

        let header_chunk = build_chunk(format.header_tag(), format.header_ver(), &header_payload);

        // Outer mission chunk
        let mut mission_payload = Vec::new();
        mission_payload.extend_from_slice(&header_chunk);
        mission_payload.extend_from_slice(&elem_chunk);

        let outer = build_chunk(
            format.mission_tag(),
            format.file_version(),
            &mission_payload,
        );

        let (_dir, path) = write_temp_file("soldiers.bin", &outer);
        let file = SbFile::open(&path).unwrap();
        let mut reader = ChunkReader::new(file);

        let mission = load_mission(&mut reader, format, &|_| false).unwrap();

        assert_eq!(mission.soldiers.len(), 1);
        let s = &mission.soldiers[0];
        assert_eq!(s.position_x, 100);
        assert_eq!(s.position_y, 200);
        assert_eq!(s.profile_number, 3);
        assert_eq!(s.money, 50);
        assert_eq!(s.path_id, 10);
        assert_eq!(s.alert_path_id, 11);
        assert!(!s.tower_guard);
        assert!(s.subordinate_ids.is_empty());
    }

    #[test]
    fn named_spawn_records_preserve_slots_scripts_and_summary() {
        for (format, version) in [
            (LevelFormat::Demo, 3),
            (LevelFormat::Fullgame, 4),
            (LevelFormat::Fullgame, 5),
        ] {
            let mut payload = 2u16.to_le_bytes().to_vec();
            for (index, name) in ["Placeholder_1", "Second spawn"].iter().enumerate() {
                if version == 5 {
                    payload.extend(build_string(name));
                }
                payload.extend((500 + index as i16).to_le_bytes());
                payload.extend(600i16.to_le_bytes());
                payload.extend(8u32.to_le_bytes());
                payload.extend(7u32.to_le_bytes());
                payload.extend(2u16.to_le_bytes());
                payload.extend(3u16.to_le_bytes());
                payload.extend(1u16.to_le_bytes());
                payload.extend(4u32.to_le_bytes());
                payload.extend([1, 0, 1, 0, 0, 0, 0, 0, 0, 0]);
                payload.push(u8::from(index == 0));
                if index == 0 {
                    payload.extend(build_string("SpawnScript"));
                }
                payload.push(2 + index as u8);
            }
            let spawn = build_chunk(format.beamme_tag(), version, &payload);
            let mut group = 1u16.to_le_bytes().to_vec();
            group.extend(spawn);
            let elements = build_chunk(format.element_tag(), format.element_ver(), &group);
            let mut header = vec![0; 8];
            header.extend(build_string("TestMap"));
            header.extend(0u32.to_le_bytes());
            let mut mission = build_chunk(format.header_tag(), format.header_ver(), &header);
            mission.extend(elements);
            let bytes = build_chunk(format.mission_tag(), format.file_version(), &mission);
            let (_dir, path) = write_temp_file("named-spawns.rhm", &bytes);
            let mut reader = ChunkReader::new(SbFile::open(&path).unwrap());
            let mission = load_mission(&mut reader, format, &|_| false).unwrap();
            assert_eq!(mission.beam_mes.len(), 2);
            if version == 5 {
                assert_eq!(
                    mission.record_names["spawns"],
                    ["Placeholder_1", "Second spawn"]
                );
                let encoded = bitcode::encode(&mission);
                let restored: LoadedMission = bitcode::decode(&encoded).unwrap();
                assert_eq!(restored.record_names, mission.record_names);
            } else {
                assert!(mission.record_names.is_empty());
            }
            for (index, spawn) in mission.beam_mes.iter().enumerate() {
                assert_eq!(spawn.index, index as u16);
                assert_eq!(spawn.position, MapPoint::new(500.0 + index as f32, 600.0));
                assert_eq!(spawn.direction, 8);
                assert_eq!(spawn.action, 7);
                assert_eq!(spawn.projection_area, 2);
                assert_eq!(spawn.sector, 3);
                assert_eq!(spawn.layer, 1);
                assert_eq!(spawn.material, 4);
                assert_eq!(
                    spawn.script.as_deref(),
                    (index == 0).then_some("SpawnScript")
                );
                assert_eq!(spawn.required_pc, 2 + index as u8);
            }
            let files = crate::sbfile::SbFileSystem::new(std::sync::Arc::new(
                robin_util::asset_fs::AssetVfs::new(),
            ));
            let summary = scan_mission_for_beam_mes_with_files(&path, &files).unwrap();
            assert_eq!(summary.number_of_beam_mes, 2);
            assert_eq!(summary.action_flags.len(), 2);
            for flags in summary.action_flags {
                assert!(flags.climb && flags.lockpick);
                assert!(!flags.jump && !flags.archery);
            }
        }
    }

    #[test]
    #[ignore = "requires ROBINHOOD_NAMED_MISSIONS_DIR and ROBINHOOD_PROFILE_CPF"]
    fn spellforge_mission_corpus_loads_all_named_chunks() {
        let root = std::env::var("ROBINHOOD_NAMED_MISSIONS_DIR").unwrap();
        let profile_path = std::env::var("ROBINHOOD_PROFILE_CPF").unwrap();
        let mut profiles = crate::profiles::ProfileManager::new();
        profiles
            .load_all_legacy_cpf(&mut SbFile::open(&profile_path).unwrap())
            .unwrap();
        let mut count = 0;
        let mut groups = std::collections::BTreeSet::new();
        for entry in std::fs::read_dir(root).unwrap() {
            let path = entry.unwrap().path();
            if !path
                .extension()
                .is_some_and(|ext| ext.eq_ignore_ascii_case("rhm"))
            {
                continue;
            }
            let mut reader = ChunkReader::new(SbFile::open(path.to_str().unwrap()).unwrap());
            let mission = load_mission(&mut reader, LevelFormat::Fullgame, &|index| {
                profiles
                    .get_civilian(index)
                    .expect("corpus civilian profile")
                    .civilian_type
                    == crate::profiles::CivilianType::Beggar
            })
            .unwrap_or_else(|error| panic!("{}: {error}", path.display()));
            groups.extend(mission.record_names.keys().cloned());
            count += 1;
        }
        assert!(count > 0);
        for group in [
            "spawns",
            "civilians",
            "soldiers",
            "heroes",
            "targets",
            "items",
            "scrolls",
            "points",
            "sectors",
            "patrols",
        ] {
            assert!(groups.contains(group), "corpus did not exercise {group}");
        }
        println!("Parsed {count} missions and all named record groups");
    }

    #[test]
    fn named_spawn_records_reject_unknown_versions_and_truncated_names() {
        for (format, version) in [(LevelFormat::Fullgame, 6), (LevelFormat::Demo, 5)] {
            let bytes = build_chunk(format.beamme_tag(), version, &0u16.to_le_bytes());
            let (_dir, path) = write_temp_file("unknown-spawns.rhm", &bytes);
            let mut reader = ChunkReader::new(SbFile::open(&path).unwrap());
            assert!(matches!(
                read_beam_mes(&mut reader, format),
                Err(LevelError::ChunkVersionMismatch { found, .. }) if found == version
            ));
        }
        let mut payload = 1u16.to_le_bytes().to_vec();
        payload.extend(20u16.to_le_bytes());
        payload.extend(b"short");
        let bytes = build_chunk(b"SCOT", 5, &payload);
        let (_dir, path) = write_temp_file("truncated-spawns.rhm", &bytes);
        let mut reader = ChunkReader::new(SbFile::open(&path).unwrap());
        assert!(matches!(
            read_beam_mes(&mut reader, LevelFormat::Fullgame),
            Err(LevelError::Legacy(_))
        ));
    }

    #[test]
    fn parse_beam_me() {
        let format = LevelFormat::Demo;

        // Build one beam-me's binary data
        let mut bm_data = Vec::new();
        bm_data.extend_from_slice(&500i16.to_le_bytes()); // pos_x
        bm_data.extend_from_slice(&600i16.to_le_bytes()); // pos_y
        bm_data.extend_from_slice(&8u32.to_le_bytes()); // direction
        bm_data.extend_from_slice(&0u32.to_le_bytes()); // action
        bm_data.extend_from_slice(&0u16.to_le_bytes()); // projection_area
        bm_data.extend_from_slice(&3u16.to_le_bytes()); // sector
        bm_data.extend_from_slice(&0u16.to_le_bytes()); // layer
        bm_data.extend_from_slice(&0u32.to_le_bytes()); // material
        // 10 action flags: climb=true, rest=false
        bm_data.push(1); // climb
        bm_data.extend([0u8; 9]);
        bm_data.push(0); // not scripted
        bm_data.push(2); // required_pc

        let mut elem_payload = Vec::new();
        elem_payload.extend_from_slice(&1u16.to_le_bytes());
        elem_payload.extend_from_slice(&bm_data);

        let bm_chunk = build_chunk(format.beamme_tag(), format.beamme_ver(), &elem_payload);

        let mut group_payload = Vec::new();
        group_payload.extend_from_slice(&1u16.to_le_bytes());
        group_payload.extend_from_slice(&bm_chunk);

        let elem_chunk = build_chunk(format.element_tag(), format.element_ver(), &group_payload);

        let mut header_payload = Vec::new();
        header_payload.extend_from_slice(&0u32.to_le_bytes());
        header_payload.extend_from_slice(&0u32.to_le_bytes());
        header_payload.extend_from_slice(&build_string("m"));
        header_payload.extend_from_slice(&0u32.to_le_bytes());

        let header_chunk = build_chunk(format.header_tag(), format.header_ver(), &header_payload);

        let mut mission_payload = Vec::new();
        mission_payload.extend_from_slice(&header_chunk);
        mission_payload.extend_from_slice(&elem_chunk);

        let outer = build_chunk(
            format.mission_tag(),
            format.file_version(),
            &mission_payload,
        );

        let (_dir, path) = write_temp_file("beamme.bin", &outer);
        let file = SbFile::open(&path).unwrap();
        let mut reader = ChunkReader::new(file);

        let mission = load_mission(&mut reader, format, &|_| false).unwrap();

        assert_eq!(mission.beam_mes.len(), 1);
        let bm = &mission.beam_mes[0];
        assert_eq!(bm.position.x, 500.0);
        assert_eq!(bm.position.y, 600.0);
        assert_eq!(bm.direction, 8);
        assert_eq!(bm.sector, 3);
        assert!(bm.action_required.climb);
        assert!(!bm.action_required.jump);
        assert!(bm.script.is_none());
        assert_eq!(bm.required_pc, 2);
        assert_eq!(bm.index, 0);
    }

    #[test]
    fn parse_bonuses() {
        let format = LevelFormat::Demo;

        let mut bonus_data = Vec::new();
        bonus_data.extend_from_slice(&3u16.to_le_bytes()); // type
        bonus_data.extend_from_slice(&5u16.to_le_bytes()); // quantity
        bonus_data.extend_from_slice(&100u16.to_le_bytes()); // pos_x
        bonus_data.extend_from_slice(&200u16.to_le_bytes()); // pos_y
        bonus_data.extend_from_slice(&0u32.to_le_bytes()); // direction
        bonus_data.extend_from_slice(&0u32.to_le_bytes()); // action
        bonus_data.extend_from_slice(&0xFFFFu16.to_le_bytes()); // obstacle
        bonus_data.extend_from_slice(&1u16.to_le_bytes()); // sector
        bonus_data.extend_from_slice(&0u16.to_le_bytes()); // layer

        let mut payload = Vec::new();
        payload.extend_from_slice(&1u16.to_le_bytes());
        payload.extend_from_slice(&bonus_data);

        let bonus_chunk = build_chunk(format.bonus_tag(), format.bonus_ver(), &payload);

        let mut header_payload = Vec::new();
        header_payload.extend_from_slice(&0u32.to_le_bytes());
        header_payload.extend_from_slice(&0u32.to_le_bytes());
        header_payload.extend_from_slice(&build_string("m"));
        header_payload.extend_from_slice(&0u32.to_le_bytes());

        let header_chunk = build_chunk(format.header_tag(), format.header_ver(), &header_payload);

        let mut mission_payload = Vec::new();
        mission_payload.extend_from_slice(&header_chunk);
        mission_payload.extend_from_slice(&bonus_chunk);

        let outer = build_chunk(
            format.mission_tag(),
            format.file_version(),
            &mission_payload,
        );

        let (_dir, path) = write_temp_file("bonus.bin", &outer);
        let file = SbFile::open(&path).unwrap();
        let mut reader = ChunkReader::new(file);

        let mission = load_mission(&mut reader, format, &|_| false).unwrap();

        assert_eq!(mission.bonuses.len(), 1);
        assert_eq!(mission.bonuses[0].bonus_type, 3);
        assert_eq!(mission.bonuses[0].quantity, 5);
        assert_eq!(mission.bonuses[0].position_x, 100);
    }

    #[test]
    fn level_format_detect() {
        assert_eq!(LevelFormat::detect(b"RHPL").unwrap(), LevelFormat::Demo);
        assert_eq!(LevelFormat::detect(b"MEUH").unwrap(), LevelFormat::Fullgame);
        assert!(LevelFormat::detect(b"XXXX").is_err());
    }
}
