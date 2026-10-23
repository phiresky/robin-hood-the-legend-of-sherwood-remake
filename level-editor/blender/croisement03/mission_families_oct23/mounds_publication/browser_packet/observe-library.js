(() => {
  // Records the bytes the editor actually fetched for mission states (index, contracts, models, frames) and the map.
  const original = window.fetch.bind(window);
  const digest = async bytes => [...new Uint8Array(await crypto.subtle.digest('SHA-256', bytes))].map(x => x.toString(16).padStart(2, '0')).join('');
  window.observedPublicationResponses = [];
  window.observedPublicationPending = [];
  window.fetch = async (...args) => {
    const response = await original(...args);
    const request = args[0] instanceof Request ? args[0].url : String(args[0]);
    const path = new URL(request, location.href).pathname;
    const selected = path.startsWith('/library/mission-states/') || path === '/library/scenes/croisement03.rhlos-map.json';
    if (response.ok && selected) {
      const copy = response.clone();
      const pending = (async () => { const bytes = await copy.arrayBuffer(); window.observedPublicationResponses.push({ path, sha256: await digest(bytes), bytes: bytes.byteLength, time: Date.now() }); })();
      window.observedPublicationPending.push(pending);
    }
    return response;
  };
})();
