"""CASI installer G8. Run from the project folder:  python install_G8.py
Originals are copied to _backup_before_G8/ first. Uses only the Python standard library."""
import base64, hashlib, pathlib, shutil, sys, zlib

BACKUP = "_backup_before_G8"
FILES = {  # path: (sha256 expected before, sha256 of new file, contents)
    'frontend/src/components/ChairPanel.tsx': ('36fe6e2f4d3c4698b31ad7ad08a96e1b8c5876f64c4d8e95d292da9c16eacd14', '7d9845b054ba8741ce1899ede343cbdb59d1fb8ff5b354c8416012128ad77b33',
        'eNqNVctu2zoQ3ecrpkLQK6WGfIG7U2wVQdtFF42LtrsgcBhpbLOmSEGknBqq/r3Dh2S5N314YVvD45k5Z87QvKpVY6ADg98M9LBp'
        'VAVRms43qqmYia4vuEeYY40Ee7NjvJnibFwT7KJQUht4Uk2pYQnxgYkWM2jlXqonmcAydyV8PEkbrAUrMJ6v59sZRBAllGJ+dQUr'
        'idAgK9mjQNAoDcoCgboBs0Nf/h8N2jRtYdoGSyi5ZtsGsSIsMFlCxaVquDkCBRqOOoWr+QV+cyw2rSwMVxIElxhzg9Wpxcxm5XIL'
        '3QUA30BsqakNWBS8WC4hUo9fsTARfP/ug0sKylaIhDqmZqRn79ISHQAvCZIcDs40fMKCIAtfaDaUzq9DRUx1W1WsObp6rSxxQ32W'
        'iWsJhioPl50vhGnJibYmQmteJn0Gl50TecyT9PDuwEun4elXGEJrpjVqbZVL+mt4RGOwAd3WVissM3hwZQFe2Zohs0etR9S6Vppb'
        'TW2Kyw5ptFqJA03mNUTD9wgyiFo5Pvbpg+Xcj7yHJH8iHppAayNmVLMW7BEF0aSf/oUsp169lSZHhX0+U2RsMZR3wDDcfjD853dv'
        'vrxf3X6mId8R9C4azagjMvbN6el+5s6nfnWQt2eBgBpMvD5wfHKwD4OtfSTgVMWNHcIwUotc+RiMsYAl9XnZMrFuuN67nJ9CBHyE'
        'cPfWpY4Z7WNYGhoGa8VkeZx0H5lEEXfgdJuBm8MHVgPJHYKZB16PZ9mv/A+9n7SX1MHtJbJy+5aGPY6HNJPdUnQpNP9HuvKpO0zS'
        'DRdk2Di+m8Hh3l1EL+KbpmHHlGv3GR8SePkSDqlAuTU7t9b/Jq5KmHzsXLjIwzosaigEOeWWVbiMdlyaKP8y3E6gj5IKa67t1fPe'
        'QMGkVMZKIrdIN9QRNImA6WJeDwm7wUVpxWrqdI/HGRhuBPqG44Cj0hr9DAiy7Oitn7ZS25lE+Ygm/O6/vHOZ+sWcvk+OOqeSrXV/'
        'xpz29pwgVrU5RvmtclezHSCW0+79K4NFK/JpUsfF7ssMuKOxENz3zfu8G2/ghDoTPLcflKA/UZ0HrkOdJBkOOzfaoeuceqb5PSPS'
        'H6VZOf/4uanW1K35WSVHypcLsxltNNLZ97m1tJLbvNs/89fWZ8TFn4O/bg7npH/DeaTst+LXnJ/x5I1U8liREcthp8zJpewpG5P+'
        'zIwu2n1Pa3U5dvuQpF8Vl7G9NZJ+Ov3Q4WJuA+5m/AF1e6i6'),
    'frontend/src/components/ResultSummary.tsx': ('', '65e02b80cb447ab1ef3bca846cb58ba083f3a6e0211d6dc31e8fa103131254eb',
        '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'
        'DCOfxut0YP8D3/Z3Hg=='),
    'frontend/src/components/RunProgress.tsx': ('e1955b57345cf150e86d8870ab6a8783b02bc66b688a835e9f2085aeed977d45', '516b9e1a8112bf12356db6bf49fa4f1c206e8e3df6f3b100a0191a1f57215715',
        'eNqFVdtu4zYQffdXzBLFQgoceVugfYgvQdoYixSpd2snuyiCIEtbY5uIRAok5cRV9BV97df1SzqkLpa7WTQPDiXNnDkzc2Yo0kxp'
        'C3afIRQwz+XCcotQwlqrFFgUDdwnw4a93kpJY2Fxc/F+uoAx3PUA7tj008X17cXN1ew96wOb407gE2oDGnkMe5VryLTKlOEJu+97'
        'j/l0Pv10Nf3s7BdIoDEkSj02ny+n11c/T+ct5C8qzbgWcgMO2jRmi+nF9fTSY/Cd+2q3SEFXSsfO5B64AU+YiK9zubJCSUiFzC2a'
        'wFiu7RkY63FfQOZJQv9yGeNaSIzD9ltBwaq8LaXs/eAcLqlEEbEyWEGFcAYzPhuSsVhDMMvTJepIGHoX2DAkXjbXEhgbtnApwf3G'
        '7TZK+XPwrl+d11QIHQQeXqqnIIRTIPAB/PSO/sLQuddYKYzge6LCFo4AUg3RGCoCl8DrPIFvFCNmX6ir0iWzVhr4UuUWvivSsrai'
        'I4zH4wrMmTPDyi/DXtnrDU5O4AKyhAvpurjRLsSK6ziCmQLcobTUug1waqFUkKoYE5A8RXMGKZd844QQK/pmQSJxpB6lEZwMevjs'
        'VUfl5nlioW0QMf1YBwoK0LmE8gz84ayjzbDTFqr/BqmWZBLVZ0qGRPbxw9xLyKV1pClKsTU+9GOVa+3yGdcCj0gI8RUJ4jkI7h5x'
        'fx/CeAJ08PjeOTx461b3FRPc8STnVmlDOIlFaip6gDdIsnhYbbnQHXerLE+cawMTJSg3dgsvL/DjwSxW0qUq8QkWaIMqEJH+bxCM'
        '/Dj7QrRMHtQONU8SFpLkssZ04WUeYBRzyw+0H0QM504PYRhGRvyJX6Uat5l6Akal+Fp4jZU962o3oCPAyGDV9FXCDY1KimPmxNVK'
        '7dQ9MaDh56eJ2NHnTCXCIpt4f0LIur64x6VWT2wyrbJw0B3hjgZZ41fU/be5qVj+fju9pWVCUglqEwKftEd62P4wGZmMH5E1mZAS'
        'dc1wK+IY5ZhZnSODweQzF7YZOmFpNCnz0YBwurBHCZh8ySYfqMV4SICYGuCWZtqKFCO4svAkaFlVm2i5d9CYrKNOdgQ7aM5uMX0r'
        'pVjsjkqvcmnZpKiWkpCBU1u/kmZYglpD4c/laECe/5PFYR62fIdAsyTMtloAgspBY5Uh/dC8kR81J6Xjt1Iom26r5CiOG0HDDi5F'
        'Pbhe3W5k+5DwJSb3fRBel0WHc708HkWWeSk3g324neDtW3jTip0emg0xATHsILmFX+O0i97dJ8Ovo/nt1a6qV9Tn96/wb5to9JJu'
        'gur9qPvWtceva9aNVBMYJcKlNC7op+xUrfAcykqxNVj9suLiYxG6sZg59PZKLCddsyo42f3z919QsSgLX22SRyImB0rloX8Dlbw+'
        'uWulnPKa2/lor8m4s1ZMeO5+3Fpkv+ZVSd3lx8oIbrbCQG5yWnF7sPwRaW5gTauyho3gD5XT7SXppnSatM4+cxeGu75WtL9gyVeP'
        'h0kaDeoF5R5DdyH+C7r+1eg='),
    'frontend/src/components/common.tsx': ('c54e7e0d65bfcfcccfac770c9fffb690165c11af5ef0f0546c78282d3ad21830', '7af960025d15c9b6b2bad4dffd8c59b64b5dece5a7d0948b2ca66e33396786b4',
        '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'
        'mhXWt7f/AG4A9LM='),
    'frontend/src/screens/ProposalScreen.tsx': ('c5edc6bf193b1167b901adb41e4b6035d6a3ab5e685733661357736dca91a613', '7c343f6988f124320cd9551525ff69a2897fe2736be4f63aada1745ef2810ba2',
        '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'
        '0d1yeq4HbNGUmdM+YnzNq8T6RTuDugP8L4bLtI8='),
    'frontend/src/screens/RunScreen.tsx': ('004da0a9248d21a59ddf4f480610a13a78cbcb5d071452ea622e74cbbc6f5ee3', '410f5d9e595ef8e4ee4e95f982ba42ec570fb84c0bd1401bffec774021d8c122',
        'eNqlV1tP5DYUfudXHKJqlZGGhLZvkISyW1ihpVOWy74gBCZxZiySOGs7XDQ7v6vv/WU9tnNxBoZK7dM49rl+5zvHHlbWXChYQiPp'
        '14aKl2m/+lQwWilYQS54Cd5vilRSkfQhFJSkaue7lvH2t5hj4SjPaTqoGEFX5JRVD8bBGRGklGZ5QYlIF3ZjrLkjeKOo2Ml46RqZ'
        '08FDEISkZsPpOZVNoS6asiTiZZBJOR5XmI0MRxLripfkXr6jpY8dlaY6E3wuqNygM5y74R8JwcVH/jyFU04yVs3dZBz1C0UUdTT1'
        'dyM/LVi9Udweu87Ozv88Pjk9up0d/nF0MQVFn0fY5VyUxKmQeqkpamHkNuGpXppAXC0tpQPbos9GK6M5QWHImypVjFdGKRWUVv4E'
        'llsAKUfmoF3RVCcZxOB5aC4eeOBP9nup1LIuXqOhK3ItDWVurJDLH1cKnTlWfB0HgCHtF/qyB9ceCnhTG9PNdDg9rvYA444TTbSo'
        'yz/x70IUleFPS6OxuptYHWyJgl6yku7Brt0RNKcqXZxUyN1HUqC178acjaALT5p6YYTfA72kQUYUOQjs9n4rKqhqRNXLxgjd16uj'
        'q6PfPfjxY7R9fjWbncw+e3AAv+zu7sIe5KSQ1Bpa6cBWDja9c8zllWMrkrOKyQXV5XL9fDs8PXnt/WRm9x30DX/+pQBGZqjBBvwt'
        'FV8VILTqWAegFbkvaLbXB93liz/9VPJ9pwosB98mMGkZF7AKi8UQDBMvo9JfjqKtBa+5RFC9mxbL1RSpaIxMWyM31qe2rpFl8oxW'
        'usUnXSWjruefFkTFXvelqQhhst/qbndlGfS6qQFUL2KNQWCWK+CIkBIv8dImqE9aCvqTVWvVFkWbdIpuYm1PqCKs0IywvRUsiPQ9'
        'Re49hzX3OPxRQqsGecGfbO0znjalHkGae3dhjQUyEh1etwybBfmIR+3OmxLaTZusb0oUJW0TRDWiS6SckZLGXiqaEqdwEum7BBSP'
        'lzqsVbJ8Lyzvow5dcVALCqSuC5YSPak8jMs7p49MUjxiErqQvFUUagddDADLviE+fGjZbUDUn9sdfLiOEvj7L+ij8w4QxJg/4ihg'
        '9MlLjpui6NBuXURhshrcvGfKS9w8pL3DHCtRWPeg/Q/CbHWhaETdNj8+xLsEux9j8/uIo4w9ugWqSUUxRVLNqfBA8AL3cEQK5Q1g'
        'otbi1+QSk6DYdI2pBWQsg4p3kycKUcJVqNsSmyTgAIs64zY5KPGKJXMKT0RiaVIuMpoFngtHa+EztyRuEeyqDaTKzH3BFJA5YVUw'
        'Uo1CTLH7nHS1Wm67jHCx2l7DKnJfCugmNolopHtbb5CrHx7GxIa5YSfoJkuvSWBNb+CBPRxR4b0AO/Y7VHDhXjpiwVuXxVj3v1Op'
        'oxPSQRe/xK7PLKNS3hQZ3FMoSUbXCWXUmiIZxdleArf4/pQ484KS1L4vpsAMQlHB4IEiYAznjX5L+WKCLCtYon/Q1jgblzYj6owa'
        '/WAdhNe5/ZysDUzFVEFXEElEaDQc9euQVTn3km9USI2B1Xy0XxilVsFhgTbX3YzG7IJViLJVTknRu8SBZDcVr1nq7o6emtddvDkr'
        '6I3uVnfDMYPtoMf/WquaeJwnuS1R7JbKGVQDfVpIXQq1fbdT8DleGu3MTLAj2wcMItLuRc4L257F7gjUDrGk1sV6pUdlxkslGv8R'
        'eTN+g138dmXdK2Gw3hLIbuDFvNr6BzdKXF8='),
    'frontend/src/styles.css': ('64c4c98943057396f55e3efdf99e808b3c694335f498147a273c1084a606db2b', '5d4273f421806120367f77a00850892cc3aefc159079557a5f64383837eee89b',
        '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'),
}


def norm_sha(data):
    return hashlib.sha256(data.replace(b"\r\n", b"\n")).hexdigest()


def main():
    args = [a for a in sys.argv[1:] if a != "--force"]
    root = pathlib.Path(args[0] if args else ".").resolve()
    if not (root / "api" / "casi.py").is_file():
        print("PROBLEM: run this in the project folder (the one that contains api/casi.py).")
        return 1
    differs = []
    for name, (before, after, _) in FILES.items():
        path = root / name
        now = norm_sha(path.read_bytes()) if path.is_file() else ""
        if now not in (before, after):
            differs.append(name)
    if differs and "--force" not in sys.argv:
        print("PROBLEM: nothing was changed. These files are not as this installer expects")
        print("(an earlier stage is missing, or you edited them):")
        for name in differs:
            print("  " + name)
        print("Install earlier stages first, or add --force to replace them (they are backed up).")
        return 1
    failed = 0
    for name, (_, after, blob) in FILES.items():
        path = root / name
        try:
            data = zlib.decompress(base64.b64decode(blob))
            saved = root / BACKUP / name
            if path.is_file() and not saved.exists() and norm_sha(path.read_bytes()) != after:
                saved.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(path, saved)
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
            if hashlib.sha256(path.read_bytes()).hexdigest() != after:
                raise OSError("checksum does not match after writing")
            print("written  " + name)
        except OSError as error:
            failed += 1
            print("PROBLEM  %s: %s" % (name, error))
    print("Done: %d written, %d problems." % (len(FILES) - failed, failed))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
