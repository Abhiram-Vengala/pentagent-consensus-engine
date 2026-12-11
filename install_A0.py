"""CASI stage A0 installer. Run from the repository root:  python install_A0.py

Writes each file with its exact content, keeps a copy of anything it replaces in
_backup_before_A0/, then reads the file back and checks its SHA-256.
"""
import base64
import hashlib
import sys
import zlib
from pathlib import Path

BACKUP = "_backup_before_A0"

FILES = {
    ".gitignore": (
        "59d155bf5be5e2fd5ffcdb63f2b6bb5bed16f663ac2199f82f690b22931427ef",
        "eNpNjtEKwjAMRd/zFYJvA9NPCl2bbcXZhDYV5tfbVRRfLjmX5OYi5yeUlqsDIj2CDxsTOZiwA3QxrkbDdoDboWIb19TX8dlPHXx0"
        "Ql7XW8qLOIDrZZfg90v05uEUF3xNGOfpQ6IqxVpOlrgHDa9KK+FHTXfxsZMWmZmkmTbDV1Kg2Yd7U5p5kcI0jXdLkWycI3wHlyUy"
        "PSS2/cz82TFV+0Ps3XF0hTfeCVxK",
    ),
    "api/opportunities/__init__.py": (
        "a674eca9c6f94a4dbc9cbc2086217c3319b0f8dc537fb76623df38dd6860e574",
        "eNpTUlLyLyjILyopzcssqVQoSi3OzyktyczPU9AILklMT1Vw1NRTUlLiAgAh3Qz8",
    ),
    "api/opportunities/identifiers.py": (
        "21b68f7c408ae6d6c23e2708a625d7e04fd0dc8550d5780539319c6013f0d7d6",
        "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"
        "AP+tEe8=",
    ),
    "tools/probe_sedia.py": (
        "634489f55f633fd52be6829f02023a64a75a0dbdde64b8e8817a59631fbfabc0",
        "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",
    ),
    "tests/test_resolver.py": (
        "7ab70858dc8c44e3cbe403318283cd3ebd0831dad6f44cd15eafa4c2aa651d25",
        "eNq1Vdtu4zYQfddXEFzAKxe62WkKNICxzSrebYBsEqz3qd1CYKVRRFgiVZKK4wYB+g/9w35Jh7Jsy3FqBwtUDyI5HJJz5syFUnop"
        "6saQminNxR3JpSKmAKJAy/IeVECuJRFgFlLNA0qpw6taKtRfGtDGcXIlK8JqHsjayhvBDQcd8AyE4TkHpUl3omImLZI5LL32MUi4"
        "fdhxvtzcXsZkQujPN58vf7m59uOrE38cjX/wo7Efz/xpHMd+NKJOfH51dUSPOu/PZ1OrVBhT67MwhDSARsma4RBykcswb0SGSH0D"
        "IkPzwh3DQztnZahTBSB296jjOD+tcAcVQ3cgDFaBUfxPcKmBB0M98qtD8GsxedtpUMoFKHe4EuWUkMdW/vRV0E72lnYiGrxdidZA"
        "//nrb4SKfwsWh2hsJTP8WchWMMKHyRsCgmRMF6B3jj/301ex9qhHDn1vyEKxuoaMcEEYub344Pw2dDLIifVAYmTN04Rnia6hLNGh"
        "2rUuGJ61j7cMZ0hEj+rVfrvNtAZlOq1esJDJZOWwF7TmXGRJwYUhXGNQCjhIx/ZOS4oNHe8lj1gnbMSfZvH5Sn77oduafo5XktmX"
        "j7QPXxeshoSVaEciABMlySDFR3WC2ZNYW92tCYec0tM66preions2xzTqHITpjl9tPnyFLZk+hkYxksdrgPRO660DuxXKT+9kwpT"
        "bnIxncWDmt3BdVP9juvRIGVlebkBN3m0fD0NuJ4+sNR8soVjYlQDr3okpIGCumQpgl1XAUslxezbD2BrRoLhO9cueuYQUXa7z5C7"
        "R5G3x8jQsuauqgGh7Yt0iPRsjLDAEw1MYWm0ViQLbnAmxV3yRwNq6XYW4eNojrtBbs9pH4u1X2Nxk5qV+t1rnej0kpwOtGGm0ZOT"
        "UfTj96fRyOsm4/XkZPBfpNnFDGNqchoNNJbJ98sJXqbMBTNAh/+HI7s0tkB33VhxbbtXUjJcFMu6AJHc8XvMRpbcM8WZMO4hbg/1"
        "FCwEL2Vmd61uDTty3lsVtZ1rNu1wH34LdrvfnX1186E22u2IQ4G1WdqJhrRR3CyJzImWuVkwBb3aR3erY5do2y76wKq6hCCV1bOk"
        "O9K0n9/T68YB3PMy6G7+llsPJsM2aNc2PFDyHTmNoshri+RuMWjEXMiF6Deqsz3S+7ubWvsvfwLsBA==",
    ),
    "tests/test_probe.py": (
        "ca96ceb69a8d8d4c5cc960c3b84905e654deb13b94181d84c964913d6df71958",
        "eNqdVm1v2zYQ/q5fQRAYKgEulXQFBnhxgMxNsAJZEnTpl2UGwYjnio1EciRlOwv833fUi2MnTrpWQEKLujs+99xzJ1FKr0sg1plb"
        "IHXjA/GNW6gFEKHvQ6n0FxLic+OCqIg04Bn5BN4a7cGTEhwa4l8tJJDG/kq0IRrC0rg7RilNVB09SbdU6pY1QVXD7ldv9PD7X2Xn"
        "qoJk7kxNrAglGvdu5Apvk8GwDMGukuTPq9MpmTwJzLyFgscQPAbjlSlEUEanCcGLtklyD1IJOmqjprwz5Blz4E21gDRjFhPSwd8c"
        "zkhOaDCm8jT+2nJn9p5mSUfaMxC1kQ3GbGFEQGnEmrWIWWWQKMdghTg7u7SNkiVJImFOXKPTUFseGRiRUmhZgcvGLf6lCmWXPptW"
        "CiGmwQnt49mTbvsPU9xdD3vp4D0ic1NVZskdQndQBD+5dg1kRHhStIG6+PGymE4LiF3F/2n3fEQGTNnGUriijDJBexZRd08chMZp"
        "YkeE/q0p+2qUTi2rlAaPOPois7+UPcM17WNkTIsaKuVDOvAQwAfEWxgnPZYIKlwwyp3nmBSXZqkjk37DVU/R3LgaEdFIhx/nORQM"
        "GmeswCVf5QFq+zba5GKeR8nyxjIr57THHo9D9wdaQxBSBEHHeKMkUqAQhMPbm46d68urj9MZZlmIqvq4x2B6cn4+G23Y2nPR20Z+"
        "gXC5AOw3WEbX2BBMNrX1KWJAfO35jcXlcL3OvhEvGKuKqdFSRc37GHD+5kiQ0sF8Qh9i3mt6HJejXBy/eS3Wvusx1IbdlagtlrMw"
        "dQ4LVH6k8njVRp+t10l7Qqxmr8TUwT8NFjZ71JtCyXebrHEVKw0OoAkWUFjFAhQl264gHe9g7rXWSX+YSem7g4NRO1kmD8gIDi18"
        "0lQh0nGI9XKbu5uu3rN1to3Ghw3MiCiLaCJl//vowuiAcpjc0p+uPpy9PWS/DMORPh603//9wXvsNFiFCdUGrVtzbCUHsZ9HJHaJ"
        "R33uHxKttfAecEj2abJBx2xXazezNDKUsYiMNbHpDylRuj9pJ5JEJpRux+iYXFxek7PLzxcfXrTGw3JvGleAz51Y7nRZ9Glz2HHx"
        "d8pakJieCfjSaUnxZFN0IqTEbPyYvCq7LTxbEwQw4e4txhvtQBSluMXRjBlVFcdGlQ3i5IJ3nk+nyevSdUJ5GOax0RoH66lzxqXU"
        "zOdx4tHRoO3J4N2VlP9QST9ffDo9mf5+8tv56Va2yJjsaTc2bjQa278nvzNhYRW2uN+ip9GwwhdUAMl9KSxSIQ3HMvDCCV8+pWML"
        "Nn8GuRL1rRRDwuO9rdFJ+6gMdXVcCxX7ROgCjvJ2h2a7+UY5xE+PASJpIT5LPUpS4IdJ0dTYdi/oYHjzcSwN76TFlW9T9WIB8vsq"
        "/9LQasXYq5P+4MDALsAkvzUpfj54hyqB+C3hcc4N3zk41R6H8xaYXLQ9sn7UH/8e6XWNeZ9q5oNwwccPkXS31WkWpyTRG5llyX/D"
        "pmFJ",
    ),
}


def main() -> int:
    root = Path.cwd()
    if not (root / "src" / "pentagent").is_dir() or not (root / "api").is_dir():
        print("PROBLEM: run this from the repository root (the folder that holds src and api).")
        return 1
    problems = 0
    for rel, parts in FILES.items():
        expected, blob = parts[0], "".join(parts[1:])
        try:
            data = zlib.decompress(base64.b64decode(blob))
            target = root / rel
            if target.exists() and target.read_bytes() != data:
                saved = root / BACKUP / rel
                if not saved.exists():  # a second run must not overwrite the original copy
                    saved.parent.mkdir(parents=True, exist_ok=True)
                    saved.write_bytes(target.read_bytes())
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(data)
            if hashlib.sha256(target.read_bytes()).hexdigest() != expected:
                raise ValueError("content check failed after writing")
            print(f"written  {rel}")
        except Exception as exc:
            problems += 1
            print(f"PROBLEM  {rel}: {exc}")
    print(f"\n{len(FILES) - problems} written, {problems} problem(s).")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
