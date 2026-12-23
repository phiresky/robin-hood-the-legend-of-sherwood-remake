// The published Full package is RHDDNA18. Its content digest outlives the
// engine that built it, so a newer Demo release can still advertise it.
const FULL_V18 = '6f25e9be9f07710a78835dace27cde5b0d1b06237b7544271365536cebefe68c';

/** Only ordinary launches use this pairing. Replay and invitation builds are pinned separately. */
export function missionRuntime(
    latest: string,
    fullManifestSha256: unknown,
    requestedEdition: string | null,
    hasSharedReplay: boolean,
): string {
    if (!hasSharedReplay && requestedEdition === 'full' && fullManifestSha256 === FULL_V18) {
        return '2a5b8370efb1';
    }
    return latest;
}

/** A replay's edition takes precedence over ordinary game-launch options. */
export function fullGameContentBuild(
    latestBuild: string,
    requestedEdition: string | null,
    recordedRun: { readonly edition: 'full' | 'demo'; readonly runtimeBuild: string } | null,
    hasSharedReplay: boolean,
): string | null {
    if (recordedRun !== null) return recordedRun.edition === 'full' ? recordedRun.runtimeBuild : null;
    return !hasSharedReplay && requestedEdition === 'full' ? latestBuild : null;
}
