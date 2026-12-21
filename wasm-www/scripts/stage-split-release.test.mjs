import assert from 'node:assert/strict';
import test from 'node:test';
import { checkBuildIds, splitPlan } from './stage-split-release.mjs';
import { DEPLOYMENT, EXPECTED_PUBLIC_ROUTES } from './verify-cloudflare-deployment.mjs';

test('rejects a moving checkout during either build', () => {
    const commit = 'a'.repeat(40);
    const manifest = { commit, short: commit.slice(0, 12) };
    const engine = Buffer.from(commit);
    const validator = Buffer.from(manifest.short);
    checkBuildIds(manifest, engine, validator);
    assert.throws(() => checkBuildIds(manifest, validator, validator), /same commit/);
    assert.throws(() => checkBuildIds(manifest, engine, Buffer.from('b'.repeat(12))), /same commit/);
});

test('split release preserves archives and switches latest separately', () => {
    const short = '0123456789ab';
    const plan = splitPlan(short);
    const routes = [...EXPECTED_PUBLIC_ROUTES.filter(r => r.pattern !== plan.switchSite.pattern),
        ...plan.prepare, plan.switchSite, plan.switchLatest];
    const matches = path => routes.filter(({ pattern }) => pattern.endsWith('*')
        ? (DEPLOYMENT.publicHost + path).startsWith(pattern.slice(0, -1))
        : DEPLOYMENT.publicHost + path === pattern)
        .sort((a, b) => b.pattern.length - a.pattern.length)[0].script;
    assert.equal(matches('/?run=abc'), plan.workers.public);
    assert.equal(matches('/assets/old.js'), DEPLOYMENT.publicWorker);
    assert.equal(matches('/legacy-replay/?run=abc'), DEPLOYMENT.publicWorker);
    assert.equal(matches('/assets/' + short + '/game.js'), plan.workers.public);
    assert.equal(plan.switchLatest.pattern, DEPLOYMENT.publicHost + '/wasm/latest.json');
    assert.equal(matches('/wasm/latest.json'), plan.workers.runtime);
    assert.equal(matches('/wasm/' + short + '/manifest.json'), plan.workers.runtime);
    assert.equal(matches('/wasm/9137a1cbaf70/manifest.json'), DEPLOYMENT.runtimeWorker);
    assert.equal(matches('/datadirs/replays/v2/test.json'), DEPLOYMENT.datadirWorker);
    assert.equal(matches('/datadirs/demo-leicester/v23/file'), DEPLOYMENT.datadirWorker);
    assert.equal(matches('/datadirs/demo-leicester/v24/file'), plan.workers.datadir);
    assert.equal(matches('/api/v1/runs'), null);
    assert.throws(() => splitPlan('*'));
});
