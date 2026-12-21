/** Stop waiting for APIs (dynamic import, WebCrypto, File) without native cancellation.
 * Their already-started work can finish, but its result cannot advance an aborted operation.
 */
export async function withAbort<T>(signal: AbortSignal, operation: () => Promise<T>): Promise<T> {
    signal.throwIfAborted();
    let abort!: () => void;
    try {
        return await new Promise<T>((resolve, reject) => {
            abort = () => reject(signal.reason);
            signal.addEventListener('abort', abort, { once: true });
            Promise.resolve().then(() => { signal.throwIfAborted(); return operation(); }).then(resolve, reject);
        });
    } finally {
        signal.removeEventListener('abort', abort);
    }
}

/** Keep parallel loads cancellable on browsers without AbortSignal.any.
 * A failed load stops its siblings without aborting the caller's signal.
 */
export async function withSiblingCancellation<T>(
    parent: AbortSignal,
    load: (signal: AbortSignal) => Promise<T>,
): Promise<T> {
    parent.throwIfAborted();
    const group = new AbortController();
    const cancel = () => group.abort(parent.reason);
    parent.addEventListener('abort', cancel, { once: true });
    try {
        return await load(group.signal);
    } catch (error) {
        group.abort(error);
        throw error;
    } finally {
        parent.removeEventListener('abort', cancel);
    }
}
