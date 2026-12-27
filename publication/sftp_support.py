"""Pinned SFTP connection and streaming checksum helpers."""
import hashlib
import os
import subprocess

def digest(stream):
    checksum = hashlib.sha256()
    for block in iter(lambda: stream.read(1024 * 1024), b""):
        checksum.update(block)
    return checksum.hexdigest()


def connect(directory, identity):
    import paramiko

    HOST = os.environ["POLY_SFTP_HOST"]
    PORT = int(os.environ["POLY_SFTP_PORT"])
    FINGERPRINT = os.environ["POLY_SFTP_HOST_SHA256"]

    known_hosts = directory / "known_hosts"
    with known_hosts.open("wb") as output:
        subprocess.run(["ssh-keyscan", "-T", "5", "-t", "ed25519",
                        "-p", str(PORT), HOST], check=True, stdout=output)
    key_info = subprocess.check_output(["ssh-keygen", "-lf", str(known_hosts)], text=True)
    records = key_info.splitlines()
    if len(records) != 1 or records[0].split()[1] != FINGERPRINT or not records[0].endswith("(ED25519)"):
        raise ValueError("Unexpected SFTP server host key")
    client = paramiko.SSHClient()
    client.load_host_keys(str(known_hosts))
    try:
        client.connect(HOST, port=PORT, username="ai-assistant", key_filename=str(identity),
                       allow_agent=False, look_for_keys=False, timeout=10,
                       auth_timeout=10, banner_timeout=10)
    except Exception:
        client.close()
        raise
    return client
