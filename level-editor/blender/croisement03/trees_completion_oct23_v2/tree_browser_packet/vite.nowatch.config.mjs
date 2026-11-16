// The normal editor Vite config with file watching and HMR disabled, so concurrent root source
// edits cannot reload the page mid-run; modules are served as they are on disk when first requested.
import base from '/home/phire/data/dev/2026/robin-hood-the-legend-of-sherwood/level-editor/app/vite.config.ts';

export default { ...base, server: { ...base.server, hmr: false, watch: null } };
