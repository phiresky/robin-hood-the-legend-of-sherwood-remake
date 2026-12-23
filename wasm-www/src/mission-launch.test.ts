import assert from 'node:assert/strict';
import test from 'node:test';
import { fullGameContentBuild, missionRuntime } from './mission-launch.ts';

test('ordinary Full links pair hosted v18 data with its engine across Demo releases', () => {
    const digest = '6f25e9be9f07710a78835dace27cde5b0d1b06237b7544271365536cebefe68c';
    const latest = 'bf903f5822e1';
    const build = missionRuntime(latest, digest, 'full', false);
    assert.equal(build, '2a5b8370efb1');
    assert.equal(fullGameContentBuild(build, 'full', null, false), build);
    assert.equal(missionRuntime(latest, digest, 'demo', false), latest);
    assert.equal(missionRuntime(latest, digest, null, false), latest);
    assert.equal(missionRuntime(latest, digest, 'full', true), latest);
    assert.equal(missionRuntime(latest, 'a'.repeat(64), 'full', false), latest);
});

test('full-game mission launch selects matching hosted content without overriding replay content', () => {
    assert.equal(fullGameContentBuild('latest', 'full', null, false), 'latest');
    assert.equal(fullGameContentBuild('latest', 'demo', null, false), null);
    assert.equal(fullGameContentBuild('latest', null, null, false), null);
    assert.equal(fullGameContentBuild('latest', 'full', null, true), null);
    assert.equal(fullGameContentBuild('latest', 'demo', { edition: 'full', runtimeBuild: 'recorded' }, false), 'recorded');
    assert.equal(fullGameContentBuild('latest', 'full', { edition: 'demo', runtimeBuild: 'recorded' }, false), null);
});
