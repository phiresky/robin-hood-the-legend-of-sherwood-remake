// Stage only new assets. Existing archive Workers and their broad routes stay live.
import { mkdir, readFile, writeFile } from 'node:fs/promises';
import { resolve } from 'node:path';
import { pathToFileURL } from 'node:url';
import { assembleDatadirCorpus } from './assemble-datadir-corpus.mjs';
import { writeDatadirRelease } from './datadir-release.mjs';
import { stageCloudflareHeaders } from './stage-cloudflare-headers.mjs';
import { DEPLOYMENT } from './verify-cloudflare-deployment.mjs';
import { DEMO_ROOT, verifyDatadirCorpus } from './verify-datadir-corpus.mjs';
import { verifyRuntimeCorpus } from './verify-runtime-corpus.mjs';
import { verifyPublicBuild } from './verify-static-build.mjs';

export function splitPlan(short) {
    if (!/^[0-9a-f]{12}$/u.test(short)) throw new Error('invalid runtime build');
    const workers = {
        public: `robinhood-site-${short}`,
        runtime: `robinhood-runtime-${short}`,
        datadir: `robinhood-datadir-${short}`,
    };
    const route = (path, script) => ({ pattern: DEPLOYMENT.publicHost + path, script });
    return {
        workers,
        prepare: [
            route('/legacy-replay*', DEPLOYMENT.publicWorker),
            route('/assets/*', DEPLOYMENT.publicWorker),
            route(`/assets/${short}/*`, workers.public),
            route(`/${DEMO_ROOT}/*`, workers.datadir),
            route(`/wasm/${short}/*`, workers.runtime),
        ],
        switchSite: route('/*', workers.public),
        // A trailing wildcard left the broader /wasm/* Worker serving the old manifest.
        switchLatest: route('/wasm/latest.json', workers.runtime),
    };
}

// Cargo can observe a new HEAD while waiting for another build to finish.
export function checkBuildIds({ commit, short }, engine, validator) {
    if (!engine.includes(commit) || !validator.includes(short)) {
        throw new Error('engine, replay validator and manifest must come from the same commit');
    }
}

async function stage(mode, root, demo) {
    const path = name => resolve(root, name);
    if (mode === 'demo' && demo) {
        await mkdir(root, { recursive: false });
        await assembleDatadirCorpus({ existing: null, demo, output: path('datadir') });
        await writeDatadirRelease({ root: path('datadir'), output: path('release.json'), retainedGenerations: [] });
        return;
    }
    if (mode !== 'plan' || demo) throw new Error('expected demo ROOT INPUT or plan ROOT');
    const { latest } = await verifyRuntimeCorpus(path('runtime'), { addition: true });
    const binary = file => readFile(path(`runtime/wasm/${latest.short}/${file}`));
    checkBuildIds(latest, await binary(latest.files.wasm), await binary(latest.files.replayAdmissionWasm));
    const { demo: data } = await verifyDatadirCorpus(path('datadir'));
    const pinned = latest.multiplayerContent.demo;
    if (pinned.url !== data.datadir_url || pinned.sha256 !== data.datadir_sha256
        || pinned.byteLength !== data.datadir_byte_length || pinned.nativeContentSha256 !== data.native_content_sha256) {
        throw new Error('runtime and staged demo differ');
    }
    await verifyPublicBuild(path('public'));
    for (const page of ['index.html', 'leaderboards/index.html']) {
        const html = await readFile(path('public/' + page), 'utf8');
        if (!html.includes(`/assets/${latest.short}/`)) throw new Error('build Vite with --assetsDir assets/' + latest.short);
    }
    await stageCloudflareHeaders('runtime', path('runtime'));
    await verifyRuntimeCorpus(path('runtime'));
    const plan = splitPlan(latest.short);
    const write = (name, value) => writeFile(path(name), JSON.stringify(value, null, 2) + '\n', { flag: 'wx' });
    for (const [kind, name] of Object.entries(plan.workers)) {
        const config = JSON.parse(await readFile(resolve(import.meta.dirname, `../deploy/wrangler-${kind}.json`), 'utf8'));
        delete config.$schema;
        config.name = name;
        config.assets.directory = './' + kind;
        await write(kind + '.json', config);
    }
    await write('routes.json', plan);
}

if (process.argv[1] && import.meta.url === pathToFileURL(resolve(process.argv[1])).href) {
    await stage(...process.argv.slice(2));
}
