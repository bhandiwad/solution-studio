"""Install the checksum-pinned open-source Linux D2 renderer for server exports."""
import argparse
import hashlib
import io
from pathlib import Path
import platform
import tarfile
from urllib.request import urlopen

VERSION='v0.9.0'
CHECKSUMS={
    'amd64':'5669ddc46b99e942cc96078f4a4e36d5e62103348f4c05179ede27802fdd87a9',
    'arm64':'ac2c028697199479acb321db1e3d68caee9f2ba492ed73caa3cd13f3829bf913',
}


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--bin-dir',type=Path,default=Path('/usr/local/bin'))
    args=parser.parse_args()
    arch={'aarch64':'arm64','arm64':'arm64','x86_64':'amd64'}.get(platform.machine())
    if platform.system()!='Linux' or arch not in CHECKSUMS:raise SystemExit('Use a supported Linux backend container.')
    url=f'https://github.com/d2lang/d2/releases/download/{VERSION}/d2-{VERSION}-linux-{arch}.tar.gz'
    with urlopen(url,timeout=60) as response:data=response.read(128*1024*1024+1)
    if hashlib.sha256(data).hexdigest()!=CHECKSUMS[arch]:raise SystemExit('D2 archive checksum mismatch.')
    with tarfile.open(fileobj=io.BytesIO(data)) as archive:
        # Read exactly one known member; never extract arbitrary archive paths.
        member=archive.getmember(f'd2-{VERSION}/bin/d2')
        if not member.isfile() or member.size>128*1024*1024:raise SystemExit('Invalid D2 executable.')
        binary=archive.extractfile(member).read()
    args.bin_dir.mkdir(parents=True,exist_ok=True)
    path=args.bin_dir/'d2';path.write_bytes(binary);path.chmod(0o755)
    print(f'Installed D2 {VERSION} in {args.bin_dir}')


if __name__=='__main__':main()
