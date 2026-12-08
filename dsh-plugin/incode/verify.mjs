// 本地自检：不启动 DSH，只用假 ctx 验证插件契约与工具实际可跑
import assert from 'node:assert/strict';

const mod = await import('./index.js');
const { name, inject, Config, apply } = mod;

assert.equal(name, 'incode');
assert.deepEqual(inject, ['tools']);
assert.ok(Config, 'Config schema 必须导出');

const defaults = {
  pythonPath: 'python',
  cCompiler: 'gcc',
  cppCompiler: 'g++',
  javaCompiler: 'javac',
  javaRunner: 'java',
  libDir: '',
  defaultTimeoutMs: 20000,
  mirrorIndex: 'https://pypi.tuna.tsinghua.edu.cn/simple',
};

const registered = new Map();
const ctx = {
  tools: {
    register(def) {
      assert.ok(def.name, '工具有 name');
      assert.ok(def.description, '工具有 description');
      assert.ok(def.parameters, '工具有 parameters');
      assert.ok(def.output && def.output.schema, '工具有 output.schema');
      assert.equal(typeof def.output.render, 'function', '有 render');
      assert.equal(typeof def.execute, 'function', '有 execute');
      registered.set(def.name, def);
      return () => registered.delete(def.name);
    },
  },
  effect(fn) { return fn(); },
  on() { return () => {}; },
};

apply(ctx, defaults);
console.log('注册工具:', [...registered.keys()].join(', '));
assert.equal(registered.size, 3);

const exec = { signal: new AbortController().signal, deferContext() {}, concludeTurn() {} };

// 1) Python 运行
const run = registered.get('incode_run');
const py = await run.execute(
  { code: 'n = int(input())\nprint(sum(range(1, n + 1)))', language: 'python', stdin: '5\n' },
  exec,
);
const pyText = run.output.render({}, py)[0].text;
console.log('--- incode_run(python) ---');
console.log(pyText);
assert.equal(py.exitCode, 0);
assert.equal(py.stdout.trim(), '15');

// 2) 环境探测
const env = registered.get('incode_env_info');
const envValue = await env.execute({}, exec);
console.log('--- incode_env_info ---');
console.log(env.output.render({}, envValue)[0].text);
assert.ok(envValue.python, 'python 探测有值');

// 3) 缺少编译器时也应正常返回（业务非理想结果不是异常）
const broken = await run.execute({ code: 'int main(){ return 0; }', language: 'c' }, exec);
console.log('--- incode_run(c) ---');
console.log(run.output.render({}, broken)[0].text);
assert.notEqual(broken.exitCode, 0);
assert.ok(broken.stderr.length > 0);

console.log('\n全部自检通过');
