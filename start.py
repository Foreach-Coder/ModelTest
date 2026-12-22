"""Prepare a project-local environment and launch ModelTest."""
import argparse
import hashlib
import os
from pathlib import Path
import subprocess
import sys
import venv

ROOT = Path(__file__).resolve().parent
IMPORT_CHECK = 'import flask, lmfpd, httpx, numpy, yaml'


def environment_python(environment):
    return environment / ('Scripts/python.exe' if os.name == 'nt' else 'bin/python')


def ensure_environment(root):
    environment = root / '.venv'
    executable = environment_python(environment)
    if not executable.is_file():
        print(f'[ModelTest] 创建虚拟环境：{environment}', flush=True)
        venv.EnvBuilder(with_pip=True).create(environment)
    return environment, executable


def dependencies_ready(executable):
    return subprocess.run(
        [str(executable), '-c', IMPORT_CHECK],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    ).returncode == 0


def prepare_dependencies(root, environment, executable):
    requirements = root / 'requirements.txt'
    stamp = environment / '.modeltest-dependencies'
    signature = hashlib.sha256(requirements.read_bytes()).hexdigest()
    recorded = stamp.read_text(encoding='utf-8') if stamp.is_file() else ''
    healthy = dependencies_ready(executable)
    if recorded == signature and healthy:
        return
    print('[ModelTest] 准备运行依赖，首次启动需要下载，请稍候…', flush=True)
    pip = [str(executable), '-m', 'pip']
    if subprocess.run(pip + ['--version'], stdout=subprocess.DEVNULL,
                      stderr=subprocess.DEVNULL).returncode:
        subprocess.check_call([str(executable), '-m', 'ensurepip', '--upgrade'])
    command = pip + ['install', '--disable-pip-version-check', '-r', str(requirements)]
    if recorded and not healthy:
        command.append('--force-reinstall')
    subprocess.check_call(command)
    subprocess.check_call(pip + ['check'])
    if not dependencies_ready(executable):
        raise RuntimeError('依赖安装后仍无法导入，请检查上方安装输出并重新运行 start.bat。')
    stamp.write_text(signature, encoding='utf-8')


def main(argv=None):
    parser = argparse.ArgumentParser(description='ModelTest · 一站式模型测试')
    parser.add_argument('--port', type=int, default=5000, help='监听端口（默认 5000）')
    parser.add_argument('--host', default='127.0.0.1', help='监听地址（默认仅本机）')
    parser.add_argument('--config-root', default=None, help='配置目录（默认 ~/.ModelTest）')
    parser.add_argument('--setup-only', action='store_true', help='只准备环境，不启动服务')
    args = parser.parse_args(argv)
    if sys.version_info < (3, 10):
        parser.error('需要 Python 3.10 或更新版本，推荐 Python 3.13。')
    if not 1 <= args.port <= 65535:
        parser.error('端口必须为 1–65535')
    try:
        environment, executable = ensure_environment(ROOT)
        if Path(sys.prefix).resolve() != environment.resolve():
            return subprocess.call(
                [str(executable), str(ROOT / 'start.py'), *(sys.argv[1:] if argv is None else argv)],
                cwd=ROOT,
            )
        prepare_dependencies(ROOT, environment, executable)
        if args.setup_only:
            print('[ModelTest] 环境准备完成。', flush=True)
            return 0
        from app import create_app
        print(f'[ModelTest] 打开浏览器访问 http://{args.host}:{args.port}', flush=True)
        create_app(args.config_root).run(host=args.host, port=args.port, debug=False)
        return 0
    except subprocess.CalledProcessError as error:
        print('[ModelTest] 环境准备失败，请检查网络或上方安装错误后重试；可直接重新运行 start.bat。', file=sys.stderr)
        return error.returncode or 1
    except (OSError, RuntimeError, ValueError) as error:
        print(f'[ModelTest] 启动失败：{error}', file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        return 0


if __name__ == '__main__':
    raise SystemExit(main())
