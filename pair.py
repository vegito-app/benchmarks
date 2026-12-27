import os, time, subprocess as sp, socket, json, urllib.request, csv, signal, sys, re, fcntl
from pathlib import Path
os.umask(0o077)
CODE = Path(__file__).resolve().parent
if not __debug__:
    raise RuntimeError('Optimized mode is unsupported')
os.chdir(os.environ['POLY_ROOT'])
if os.geteuid() == 0:
    raise RuntimeError('Check failed: os.geteuid() != 0')
job = Path(sys.argv[1])
if not re.fullmatch('job-[a-f0-9]{16}', sys.argv[1]):
    raise RuntimeError("Check failed: re.fullmatch('job-[a-f0-9]{16}', sys.argv[1])")
job.mkdir(mode=0o700)
os.environ.update(DISPLAY=':1', NESTOR_VISIBLE_DISPLAY=':1', NESTOR_CAPTURE_DISPLAY=':190')

def log(*a):
    print(time.strftime('%FT%TZ', time.gmtime()), *a, flush=True)

def gpu():
    w = sp.check_output(['nvidia-smi', '--query-gpu=power.limit', '--format=csv,noheader,nounits'], text=True, timeout=10)
    if float(w) != 200:
        raise RuntimeError('GPU limit differs from 200W')

def stop(p):
    if p and p.poll() is None:
        p.terminate()
        try:
            p.wait(60)
        except sp.TimeoutExpired:
            p.kill()
            p.wait()

def preflight():
    gpu()
    sp.run(['xdpyinfo', '-display', ':1'], stdout=sp.DEVNULL, check=True)
    if Path('/tmp/.X11-unix/X190').exists():
        raise RuntimeError("Check failed: not Path('/tmp/.X11-unix/X190').exists()")
    with socket.socket() as sock:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        sock.bind(('127.0.0.1', 18245))
    if not sp.run(['pgrep', '-x', 'strata-poly'], stdout=sp.DEVNULL).returncode == 1:
        raise RuntimeError("Check failed: sp.run(['pgrep', '-x', 'strata-poly'], stdout=sp.DEVNULL).returncode == 1")
    endpoint = f'unix:///run/user/{os.getuid()}/docker.sock' if Path(f'/run/user/{os.getuid()}/docker.sock').is_socket() else 'tcp://127.0.0.1:2375'
    os.environ['NESTOR_TEST_DOCKER_HOST'] = endpoint
    if not 'rootless' in sp.check_output(['docker', '-H', endpoint, 'info', '--format', '{{json .SecurityOptions}}'], text=True, timeout=12):
        raise RuntimeError("Check failed: 'rootless' in sp.check_output(['docker', '-H', endpoint, 'info', '--format', '{{json .SecurityOptions}}'], text=True, timeout=12)")
    sp.run(['docker', '-H', endpoint, 'image', 'inspect', '--format', '{{.Id}}', 'python:3.12-alpine'], check=True)
    if not Path('build/strata-poly').is_file():
        raise RuntimeError("Check failed: Path('build/strata-poly').is_file()")
lock = open('bench/relay.lock', 'a')
fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)

def interrupt(*args):
    raise KeyboardInterrupt
signal.signal(signal.SIGTERM, interrupt)
server = runner = None
suites = []
try:
    preflight()
    log('loading')
    server = sp.Popen(['bash', CODE / 'serve.sh'], stdout=open(job / 'server.log', 'w'), stderr=sp.STDOUT)
    for i in range(310):
        if server.poll() is not None:
            raise RuntimeError('server start failed')
        if i % 5 == 0:
            gpu()
        try:
            with urllib.request.urlopen('http://127.0.0.1:18245/health', timeout=2) as res:
                health = json.load(res)
        except OSError:
            time.sleep(3)
            continue
        if health.get('status') == 'ok' and health.get('loaded'):
            if not (health['model'] == 'Qwen4-35B-A3B-UD-Q3_K_XL' and health['max_context'] == 4096):
                raise RuntimeError("Check failed: health['model'] == 'Qwen4-35B-A3B-UD-Q3_K_XL' and health['max_context'] == 4096")
            break
        time.sleep(3)
    else:
        raise TimeoutError('model loading')
    for n in range(2):
        gpu()
        log('recording', n + 1)
        runner = sp.Popen(['bash', CODE / 'run.sh'], stdout=open(job / f'obs{n}.log', 'w'), stderr=sp.STDOUT)
        deadline = time.monotonic() + 3800
        while runner.poll() is None:
            if time.monotonic() > deadline:
                raise TimeoutError('recording')
            gpu()
            time.sleep(3)
        if runner.returncode != 0:
            raise RuntimeError('Check failed: runner.returncode == 0')
        entries = (job / f'obs{n}.log').read_text().splitlines()
        paths = [Path(v) for v in entries if Path(v).parent == Path.cwd() / 'bench/runs' and re.fullmatch('[0-9]{8}T[0-9]{6}Z-' + str(runner.pid), Path(v).name)]
        suite, = paths
        r, = json.loads((suite / 'summary.json').read_text())
        log(suite.name, r)
        if not (r['phase'] == 'complete' and r['all_tests_passed']):
            raise RuntimeError("Check failed: r['phase'] == 'complete' and r['all_tests_passed']")
        if not re.fullmatch('[A-Za-z0-9_-]+', r['run']):
            raise RuntimeError("Check failed: re.fullmatch('[A-Za-z0-9_-]+', r['run'])")
        with (suite / r['run'] / 'gpu.csv').open() as f:
            rows = list(csv.reader(f))[1:]
            if not (rows and all((float(x[-1].split()[0]) == 200 for x in rows))):
                raise RuntimeError('Check failed: rows and all((float(x[-1].split()[0]) == 200 for x in rows))')
        suites.append(suite.name)
        time.sleep(3)
    if os.getenv("BENCH_HERMES") == "1":
        log("Hermes Webapp")
        with (job / "web.json").open("w") as out:
            sp.run([sys.executable, CODE / "hermes_bench.py"], stdout=out, check=True, timeout=100)
        log("Hermes tools")
        runner = sp.Popen([str(Path.home() / "hermes/.venv/bin/python"), CODE / "hermes_tools.py",
                           job / "tools.json"])
        deadline = time.monotonic() + 800
        while runner.poll() is None:
            gpu()
            if time.monotonic() > deadline:
                raise TimeoutError("Hermes")
            time.sleep(3)
        if runner.returncode not in (0, 2):
            raise RuntimeError("Hermes scenario failed")
finally:
    stop(runner)
    stop(server)
    gpu()
    log('stopped, limit 200 W')
(job / 'ready.tmp').write_text(json.dumps(dict(suites=suites)))
(job / 'ready.tmp').replace(job / 'ready.json')
log('ready for publication')
