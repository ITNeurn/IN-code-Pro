/**
 * incode —— 把 IN-code 的核心能力移植到 DeepSeek Harness (DSH)
 * ============================================================
 * 提供三个模型可调用的工具：
 *   1. incode_run          编译 / 运行一段代码（Python / C / C++ / Java）
 *   2. incode_install_libs 把第三方 Python 库安装到独立目录（不入全局环境）
 *   3. incode_env_info     探测本机 Python / 编译器 / 库目录
 *
 * 契约要点（DSH 官方）：
 *   - export name / inject / Config / apply
 *   - ctx.tools.register(defineTool({...}))，注册随插件卸载自动注销
 *   - execute 只返回 output.schema 声明的唯一 canonical 值
 *   - 基础设施故障 throw，业务上的非理想结果（如非零退出）照常返回
 */
import { spawn } from 'node:child_process';
import { mkdtemp, writeFile, mkdir, rm } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import path from 'node:path';

import { defineTool } from '@deepseek-ai/dsh-tools';
import Schema from '@deepseek-ai/schemastery';

export const name = 'incode';
export const inject = ['tools'];

export const Config = Schema.object({
  pythonPath: Schema.string().default('python').description('Python 解释器命令'),
  cCompiler: Schema.string().default('gcc').description('C 编译器命令'),
  cppCompiler: Schema.string().default('g++').description('C++ 编译器命令'),
  javaCompiler: Schema.string().default('javac').description('Java 编译器命令'),
  javaRunner: Schema.string().default('java').description('Java 运行命令'),
  libDir: Schema.string().default('').description('第三方库安装目录（留空用 ~/.dsh/incode/libs）'),
  defaultTimeoutMs: Schema.number().default(20000).description('单次运行默认超时（毫秒）'),
  mirrorIndex: Schema.string().default('https://pypi.tuna.tsinghua.edu.cn/simple').description('pip 镜像源'),
});

// ---------------------------------------------------------------- 子进程
/**
 * 运行一个子进程并收集输出。
 * @returns {Promise<{code: number, stdout: string, stderr: string, timedOut: boolean}>}
 */
function runCommand(command, args, options = {}) {
  const { cwd, input, timeoutMs, signal } = options;
  return new Promise((resolve, reject) => {
    let child;
    try {
      child = spawn(command, args, {
        cwd,
        windowsHide: true,
        stdio: ['pipe', 'pipe', 'pipe'],
      });
    } catch (error) {
      reject(error);
      return;
    }

    let stdout = '';
    let stderr = '';
    let timedOut = false;
    let settled = false;

    const timer = timeoutMs
      ? setTimeout(() => {
        timedOut = true;
        child.kill();
      }, timeoutMs)
      : null;

    const onAbort = () => child.kill();
    if (signal) signal.addEventListener('abort', onAbort, { once: true });

    const finish = (result) => {
      if (settled) return;
      settled = true;
      if (timer) clearTimeout(timer);
      if (signal) signal.removeEventListener('abort', onAbort);
      resolve(result);
    };

    child.stdout.setEncoding('utf8');
    child.stderr.setEncoding('utf8');
    child.stdout.on('data', (chunk) => { stdout += chunk; });
    child.stderr.on('data', (chunk) => { stderr += chunk; });

    child.on('error', (error) => {
      // 可执行文件不存在等启动失败：按“环境不可用”的业务结果返回，不抛异常
      finish({
        code: -1,
        stdout,
        stderr: `无法启动 ${command}：${error.code || error.message}`,
        timedOut: false,
      });
    });

    child.on('close', (code) => {
      finish({ code: code ?? -1, stdout, stderr, timedOut });
    });

    if (input) child.stdin.write(input);
    child.stdin.end();
  });
}

function tail(text, limit = 4000) {
  const value = String(text ?? '');
  return value.length > limit ? value.slice(-limit) : value;
}

function defaultLibDir(config) {
  if (config.libDir) return config.libDir;
  const home = process.env.USERPROFILE || process.env.HOME || tmpdir();
  return path.join(home, '.dsh', 'incode', 'libs');
}

const LANGUAGES = ['python', 'c', 'cpp', 'java'];

function sourceFile(language, code) {
  if (language === 'python') return 'main.py';
  if (language === 'c') return 'main.c';
  if (language === 'cpp') return 'main.cpp';
  const match = /class\s+([A-Za-z_$][\w$]*)/.exec(code);
  return `${match ? match[1] : 'Main'}.java`;
}

// ---------------------------------------------------------------- 插件
export function apply(ctx, config = {}) {
  const settings = {
    pythonPath: config.pythonPath || 'python',
    cCompiler: config.cCompiler || 'gcc',
    cppCompiler: config.cppCompiler || 'g++',
    javaCompiler: config.javaCompiler || 'javac',
    javaRunner: config.javaRunner || 'java',
    libDir: config.libDir || '',
    defaultTimeoutMs: Number(config.defaultTimeoutMs) || 20000,
    mirrorIndex: config.mirrorIndex || 'https://pypi.tuna.tsinghua.edu.cn/simple',
  };

  // ------------------------------------------------------------ 运行代码
  ctx.tools.register(defineTool({
    name: 'incode_run',
    description:
      '编译并运行一段代码，返回退出码、标准输出与错误输出。'
      + '支持 python / c / cpp / java，适合验证生成的代码是否真的能跑。',
    parameters: {
      code: { type: 'string', required: true, description: '完整源代码' },
      language: {
        type: 'string',
        enum: LANGUAGES,
        default: 'python',
        description: '代码语言',
      },
      stdin: { type: 'string', description: '程序的标准输入（可选）' },
      timeoutMs: { type: 'number', description: '超时毫秒数，默认取插件配置' },
    },
    output: {
      schema: {
        type: 'object',
        additionalProperties: false,
        properties: {
          language: { type: 'string' },
          command: { type: 'string' },
          exitCode: { type: 'number' },
          stdout: { type: 'string' },
          stderr: { type: 'string' },
          timedOut: { type: 'boolean' },
          durationMs: { type: 'number' },
        },
      },
      render: (_args, value) => [{
        type: 'text',
        text: [
          `$ ${value.command}`,
          `exit=${value.exitCode}${value.timedOut ? ' (超时)' : ''} 用时=${value.durationMs}ms`,
          value.stdout ? `--- stdout ---\n${value.stdout}` : '',
          value.stderr ? `--- stderr ---\n${value.stderr}` : '',
        ].filter(Boolean).join('\n'),
      }],
    },
    async execute(args, exec) {
      const language = args.language || 'python';
      const timeoutMs = Number(args.timeoutMs) || settings.defaultTimeoutMs;
      const started = Date.now();
      const dir = await mkdtemp(path.join(tmpdir(), 'dsh-incode-'));

      try {
        const file = sourceFile(language, args.code);
        await writeFile(path.join(dir, file), args.code, 'utf8');

        let command;
        let commandArgs;

        if (language === 'python') {
          command = settings.pythonPath;
          commandArgs = [file];
        } else if (language === 'c') {
          const build = await runCommand(
            settings.cCompiler,
            [file, '-o', 'app', '-O2'],
            { cwd: dir, timeoutMs, signal: exec.signal },
          );
          if (build.code !== 0) {
            return {
              language,
              command: `${settings.cCompiler} ${file}`,
              exitCode: build.code,
              stdout: tail(build.stdout),
              stderr: tail(build.stderr),
              timedOut: build.timedOut,
              durationMs: Date.now() - started,
            };
          }
          command = path.join(dir, 'app');
          commandArgs = [];
        } else if (language === 'cpp') {
          const build = await runCommand(
            settings.cppCompiler,
            [file, '-o', 'app', '-O2', '-static-libgcc', '-static-libstdc++'],
            { cwd: dir, timeoutMs, signal: exec.signal },
          );
          if (build.code !== 0) {
            return {
              language,
              command: `${settings.cppCompiler} ${file}`,
              exitCode: build.code,
              stdout: tail(build.stdout),
              stderr: tail(build.stderr),
              timedOut: build.timedOut,
              durationMs: Date.now() - started,
            };
          }
          command = path.join(dir, 'app');
          commandArgs = [];
        } else {
          const build = await runCommand(
            settings.javaCompiler,
            [file],
            { cwd: dir, timeoutMs, signal: exec.signal },
          );
          if (build.code !== 0) {
            return {
              language,
              command: `${settings.javaCompiler} ${file}`,
              exitCode: build.code,
              stdout: tail(build.stdout),
              stderr: tail(build.stderr),
              timedOut: build.timedOut,
              durationMs: Date.now() - started,
            };
          }
          command = settings.javaRunner;
          commandArgs = [path.basename(file, '.java')];
        }

        const result = await runCommand(command, commandArgs, {
          cwd: dir,
          input: args.stdin,
          timeoutMs,
          signal: exec.signal,
        });

        return {
          language,
          command: [command, ...commandArgs].join(' '),
          exitCode: result.code,
          stdout: tail(result.stdout),
          stderr: tail(result.stderr),
          timedOut: result.timedOut,
          durationMs: Date.now() - started,
        };
      } finally {
        await rm(dir, { recursive: true, force: true }).catch(() => {});
      }
    },
  }));

  // ------------------------------------------------------------ 安装库
  ctx.tools.register(defineTool({
    name: 'incode_install_libs',
    description:
      '把第三方 Python 库安装到独立目录（不污染全局环境），装完打印目录路径。'
      + '用于给待运行的代码补齐依赖。',
    parameters: {
      packages: {
        type: 'array',
        items: { type: 'string' },
        required: true,
        description: '要安装的库名列表，例如 ["numpy","requests"]',
      },
      targetDir: { type: 'string', description: '安装目录，留空用插件配置的目录' },
      upgrade: { type: 'boolean', description: '是否升级已安装的同名库' },
    },
    output: {
      schema: {
        type: 'object',
        additionalProperties: false,
        properties: {
          targetDir: { type: 'string' },
          exitCode: { type: 'number' },
          installed: { type: 'array', items: { type: 'string' } },
          stdout: { type: 'string' },
          stderr: { type: 'string' },
          durationMs: { type: 'number' },
        },
      },
      render: (_args, value) => [{
        type: 'text',
        text: [
          `目标目录：${value.targetDir}`,
          `exit=${value.exitCode}`,
          value.installed.length ? `已安装：${value.installed.join(', ')}` : '',
          value.stdout ? tail(value.stdout, 2000) : '',
          value.stderr ? `--- stderr ---\n${tail(value.stderr, 2000)}` : '',
        ].filter(Boolean).join('\n'),
      }],
    },
    async execute(args, exec) {
      const target = path.resolve(args.targetDir || defaultLibDir(settings));
      await mkdir(target, { recursive: true });
      const started = Date.now();

      const pipArgs = [
        '-m', 'pip', 'install',
        ...args.packages,
        '--target', target,
        '-i', settings.mirrorIndex,
        '--timeout', '60',
        '--disable-pip-version-check',
        '--no-input',
      ];
      if (args.upgrade) pipArgs.push('--upgrade');

      const result = await runCommand(settings.pythonPath, pipArgs, {
        timeoutMs: 1800000,
        signal: exec.signal,
      });

      return {
        targetDir: target,
        exitCode: result.code,
        installed: result.code === 0 ? args.packages.slice() : [],
        stdout: tail(result.stdout),
        stderr: tail(result.stderr),
        durationMs: Date.now() - started,
      };
    },
  }));

  // ------------------------------------------------------------ 环境探测
  ctx.tools.register(defineTool({
    name: 'incode_env_info',
    description: '探测本机可用的 Python、C/C++ 编译器、Java 工具链与库目录，返回版本号或缺失原因。',
    parameters: {},
    output: {
      schema: {
        type: 'object',
        additionalProperties: false,
        properties: {
          python: { type: 'string' },
          c: { type: 'string' },
          cpp: { type: 'string' },
          java: { type: 'string' },
          libDir: { type: 'string' },
        },
      },
      render: (_args, value) => [{
        type: 'text',
        text: [
          `python: ${value.python}`,
          `c: ${value.c}`,
          `cpp: ${value.cpp}`,
          `java: ${value.java}`,
          `libDir: ${value.libDir}`,
        ].join('\n'),
      }],
    },
    async execute(_args, exec) {
      const probe = async (command, args) => {
        try {
          const result = await runCommand(command, args, {
            timeoutMs: 8000,
            signal: exec.signal,
          });
          if (result.code !== 0) return `不可用（exit ${result.code}）`;
          return (result.stdout || result.stderr).trim().split('\n')[0] || '已安装';
        } catch (error) {
          return `不可用（${error.code || error.message}）`;
        }
      };

      const [python, c, cpp, java] = await Promise.all([
        probe(settings.pythonPath, ['--version']),
        probe(settings.cCompiler, ['--version']),
        probe(settings.cppCompiler, ['--version']),
        probe(settings.javaCompiler, ['-version']),
      ]);

      return {
        python,
        c,
        cpp,
        java,
        libDir: defaultLibDir(settings),
      };
    },
  }));
}
