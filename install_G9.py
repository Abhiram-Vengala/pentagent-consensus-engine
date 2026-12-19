"""CASI installer G9. Run from the project folder:  python install_G9.py
Originals are copied to _backup_before_G9/ first. Uses only the Python standard library."""
import base64, hashlib, pathlib, shutil, sys, zlib

BACKUP = "_backup_before_G9"
FILES = {  # path: (sha256 expected before, sha256 of new file, contents)
    'frontend/src/components/CompatReport.tsx': ('17129d4e37a8c7dab0d221d4e8ad313c250f7f4ecf635b8837b881d7e8e06c16', '7d16a188071abb984740522e16909d2e438126c23a1349886b259bb3d41b6ab3',
        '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'),
    'frontend/src/components/HistorySidebar.tsx': ('f763baa15e5d955ea2e909cb4250c2d5919627cc69ac56b0663b9bbc6b7d29d2', '0dfd880685dee501673ca770505e01c4090c4858b0ac333cc0d1e5e30ed8bb6a',
        'eNqlVV1v2zYUfc+vuBOCQgJiydhjJtnbWncLlnltguzFMGxWomMiFKmRlFvD1e/a+37Z+CHJtOz0pU+i7j3365wripQVFwoOUEv8'
        'scZiDw1sBC8h+FkhJhXKXxKBUa5G/xhv8NMV6SLuCXu5gTnamUMf5sCC1wqLUcFLP+IZqx4XxwmqiO/98PDX+7v72Wr+y5+zxxv4'
        'vMXMR2+4KJE6Bqh9hXXU70QqLvZ3Cpc+2niln30mBBe/8i83cM9RQdjzEZ08KqR8tHmv5dstqU4gzqRhV/iLxRV4g2qqYFOzXBHO'
        'umYeSYE/IRFGcLgCyLnmEbbOBVnPdGicAJbXP/D+FhZBJXjFJaIyWN4cne/ZLehc2cQQmHoDL5aTMEiOQZELEniDVb69Y1qCHaI6'
        '2KYxGay/TRtLM3ZcIIWmseQlDsPKVqliUTPZmoQ1CQuuJWRZBsHHp9nT7F0AX78OHA9P8/nd/LcgitpCAFP4cTwewy1sdIfYNNhE'
        'mkHTpaoFg9Ai04LsIKdIyjkqcRa0bAWABEEjij5hmgXt5EE3xaFFxUR+wMxq+uYNpJ2+yaRpgWknPmBzyPpA+9oAZw9YiX12cCx3'
        '3pbHMGp0rmFNRxvF7Flt7fBjW7zyp8BlpXS7cw69RrDHKk6Tqu9tkLBElZahRdtuwp7KVGK3Zi9Y99qBYlI0ftEciaIbYUT0lvR8'
        '2Rzd96q4l2JD+WenYMHzusRMyUArt06q5Pqk0FoLue43buhsvEJwQc6RIoriYHKMsoYmTdquTjqVJaLUx/KK5CsXcbTusJCaE7kY'
        'L40Aa/jvX7g+mMsjvISJc31BKVyskIp0w2niqnh1D4s4js9Cl3obzBmHkdOodQwk6nfZStRiDDeTE4gGfYcISbsHcrrLrv0i60ER'
        '+JZaJ8HtUzNySbbWG0zO8v/tPHCWaDhuMpTXWmt6nvLYpL2FNoTqa0zfQ7XjWj+7IitSWL6ODLTadNjwLLmuSYkTxyS6IMyFz2Sd'
        'aKxmr41YvxJjVrZCbHI4+ZEtTJQeSc+BlzCdgvfemGV1u2qs+iYV3Wq+UkHTY5CKK0RXJS4IYvBDBqym1F4/UgnOnicmr8y5wOdw'
        's/IOZE6m39eG8f6C7o53nLmzdyUOlb7wLR+dlJzbo+h8XYabkSb6q/JNflDafREdoHP2UfqX01z9D+Crums='),
    'frontend/src/screens/CompareScreen.tsx': ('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'),
    'frontend/src/screens/ConfirmScreen.tsx': ('36a48614170290fea95a46b312e178950b5ed14b7b825792aae5e778707d55e9', 'b156580f3c6b0f5387e138cf06acc50094a37528c6bc4288a5280bdef8a4696b',
        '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'),
    'frontend/src/screens/EvaluationsScreen.tsx': ('315fda61f67fd520bbb82304bff4a41f34186e775174a69e335a3787703c7003', 'dd58bb843068bd316170af51c956fe90f7979c258635a8151c1d1b8ac962beaa',
        'eNqNkb9ugzAQxnee4uQpGYjVOYSlqtShzZInOOBorIBNzzYURXn38icKOF263fn73efPPlU3hh1c4UPpC9ygZFODYMLcxWy8I44L'
        'U4t9pGbwXVlnuD+pgjLkO77bydwMuibtrAyRYTSin2m2oBJ95aD0OnfKaHhrsfI4lvaUM5HebOEaATA5zxo2QwmQFKqFvEJrj1jT'
        'QWhkNp1IJ/GvnCMX8ZmwgAa/aKoe7Ewv3dA361nqKZu8P3voDF8S2QTw+WVUaEmdyOFoMZeB+3MynB5tRWA5ffsKyrxzRgtw5iCk'
        'SI/Ure5L5Ij/Yx6+vSJ3dxlXg0wifZ0LaIntnD60C/KHzdPa5Sw8mO0+ukW/j6uyvg=='),
    'frontend/src/screens/FrameworkScreen.tsx': ('f0e9f923b79798251e54a709cec2c0814acce48d2da98d8b9a66da490d04eb02', '2e735ce4465d4cfb6c55d1993a1f237e5cd76a1076d268d68696bb0df0b073c9',
        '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'
        '1ZHrVH3q4YVq0M6tN+4G9T8Ewsxn'),
    'frontend/src/screens/HelpScreen.tsx': ('68daeb0f8423b25cd8c3dd5f892f7d554056b73ba1e2abf5a1fa0b931bdc0e15', '79c0eb4495362064a25cfa69fe740526c25428ec07adc7030baf1a0ba7c01d83',
        'eNqVVEFu2zAQvPsVCx8KG1UtJNfKAtK0QXIpgthtUQQ5rKmVRZgiWZKyKxj+e5eU4dgFUqA3kTuaGQ53KYz2ARbLL48LmMPzCOB5'
        'fNsY4wlCQyBQqXEG4wWhEw0gBGOlgIfPWSrxBxgHd52upF7DO1iSrsh5eDQuoAIl9SaLiJUzuyOldWbtsG1pNn7JBj2ja+naVHWd'
        'Ih8VbxsSm7SVJDOQwYM3nRPkAXU12HMykJMItzeLB3CEFdTOJKZ2Bt+5VPdpAbKG3nRsWp9kv1ll+AfedlA5rEOSjUTCtBYd6yTN'
        '4DoROkewk6FJso/oAnyCQK1VGGgGy0YyEHsP2oQmRoEr0wX41aGSoT9JPkWH6ZjkO5UE7+Q2LreSdjE4LwwrSU7Rxih1UP0MfrJz'
        'T0N8CZDBriGXNnrAtaPLnUrWNblTSkzOTGII/OXjaES/Ld8PVFQju4C60yJIo+GelF0IZtOTKezZsSM+uIYJfwIUldyCUOj9V2xp'
        'Ptbo+FbHZSpy2dPAcgYR6KoTgCH2vEg9rRJBlC1ye4Zrrsp7sxtudWfcxhc5b73Wjbow0rUrPvu5EsA+9fSsRTuZPAcZFEe0MlX/'
        'wp00hXl5PNSJUknYUD/fJ+ihLLxFXe4lvIerQ5GnVQyAC8EZvS6PQC4N68KW+8h/iCcp8gTNlTy3NJ0eXo+QG3VKLj9G9z9RNtfl'
        'jwbDkFFlKLUef3BS12ew7iIpblepL2Lic5dPqRl5qobOkwIDN2WWCFGDqWspJE8zbVF1GI3N4EaIzqGI3ceU/IQ0XcvYI8RwJzc4'
        'WFpxO0FL6HmEqtnfmUT9NE43GWDVSi05z6QPpORarmQcoNTK8cH54C0JyX4AdxzI8Fwk48mstUq+IbKMs3MaZZFel39M7CVFkXdv'
        '3dZw1fw5/Tg6jP4AbTGtOA=='),
    'frontend/src/screens/OpportunityScreen.tsx': ('b61925ac90e96836d84f0ba712c1b70e60742e66c683cdd676f09d1d16bfbc76', '3d64d60222190c711a0864082557f545afc3e28f99d95f0e8636a81c6165b662',
        'eNqtWd1u2zgWvu9TsEJRyIAjt7PYG9dWtk2n2GC702zTwVwEQcJIdMyNTGpEKa7HI2CeZl9h7/dR9kn2nENKIm0n6M9etJEo8vzz'
        'Oz+Wq1JXNduyxoi/NzWvpVZjfPlHI6rN8HRSSKFq1rJFpVcs+kvNlal5djepBM/qo19xT/TqifTInQM10Z+gff6O91LdhV+PKt3U'
        'ojrK9crf+LqUP1aVrsbsVtRjVmrj/n+nq1VPIUkmvJT+uXeyEGcyuxOVvynT8F2BLgYfV1r5R4jPG/15zN5rnkt1+8BJUs0MJ+tN'
        'KZAjz0RtxuxDiauNkvXmo16P2UdhdHEvcp8aHkEKTzINlmSwGWzI5iy+50UjzJSZugIBLi5HbJ6yiyRJlFizc1G7DaPLZCELMFf8'
        'RutCcDVKDDCNR0By0agMHcneVHptRDxi2yeMWUaZdeR8x7N4rtuyIDW8LfGWkYP/JjZTdhHZ79Hl2K6+U1MWk5Tgn5m1QRpHE91b'
        'QQozcYdGrPU4XZTgnzEzokZHXVqWZFxgWYpK6nzKomgMUjcGdHUvvCjsUy5MLRUFrV2oNVDEx4BNWenbiq9WaF8rR5Lzmh8na13d'
        'XfVfDVhU5XG8JmXWiczZfD5nKGPiBGDPn8MHK9nw0b57DEmM0ILwjQVWDMwDovdiHCcFvxHF5Xg4Epp4y2QtVhAiYZxdXLI2ja9D'
        'ux8b+ZuY//nFi+dOg/mzrVCZzsXPH09PuoiOe+ZPLfNRez2y/IXiN4UANzx92m/CL759C7gsVtkOQpy+K/c6yI/3FhSwBpoy1axu'
        '8H7ux0slFpUwy8hKweB2hc6aBn4Z99HiOQRktKe1Om+yTBjTSWEvQSIV3CUJoUBOAq47gR666NLRQ83hj1yw2AWTNGdCIVyMWCXq'
        'plJs1uHHJH0V7hUIMcO+DnEYrc+3/q4WBP8o6moz31qx3UcwjaizZTxqHXnrBQzpMMCHb1KduZhlscw7cLEeGQyWmLKQdRwdRQgm'
        'KxHHG8Er2iVzsBYYG25cfH30bIsf2qPrkRcFFJTIwDrXXTG7enzMAMk6xIprS9MJFdcJHbmSeUBPncBFB4JEYufsU+t93PD776ym'
        'p6vgwsKCR8ws9VohLSJ6kJgHJpamv9DT9RY98tlSa0PwXXJwzZSd8aqWvJghzOsFHU2J15ZuC/gQQA9At8M+iDyAeAuH+IBUMNJY'
        'S8HmwiWmcJ4ZYeE9K7gxP/GVmEcZr/IodXdltvwh/VCxG0J/Vi8F+6uu5G9w4sem0pCq+ls0m8DW7lTpEzTNTZSiZIzTzRvOjJGi'
        'gmWyPlc5PJL/ktmk7Inl8t4nd1vJ/IdBQAKZ9KwXw4gCdGKU2ubRUkQsl4aAJ53pkpQdvqWhNrOJ3ZHOJpYMPFj6IbdfAi3cN7Km'
        'x3vrXYe234MQcrLk6hY2xMJCCHncS1MiqXkF8JwQoW9LWW3qsdxRPErPraB49dhkxym9ETwCW1tUxHgR91LdipdDpnMJbGRXS1rt'
        '2N8JwJ+yTeFfz2Q0mKY3emfsg7Y/k0VBUjurPGp9t6ftY2C+ffrVbunNv+eX/6MrSquWrjp2B91w0P4dAoUu2KspPDqM+U4L3IO1'
        'StvZkF5S+EOm/yanTeD2di/boXqC4iceaOzccKkKqcSR0rWIAvVdOuiTJDtm0Xut7/BxAaYzta6gNrbb/vvHvyI2ZdfPthb1C6Fu'
        '62Vrv8Zm5HYn1+02YpEfCrObpq7BIIi488i+RL6AvzZS1BGGTAEG7nIqoTHVKQIT6hBy9GEQGjIC+VEvFqhnEB6g5M5uUPGjsBUA'
        'wm94V52OEdYIXalIfcH+1lDDidVqP7icUOigmSm5StkHt7KCSm8KOheb0M6MV4IVEmI2B9imMz4rqw9VFANN1Mj7YpO2GXyzTygI'
        'pD7+9ooeIknPWCi4eHEl0OSrMgom98exBTYEwBKE2ZchCwHILqx8B5i8hjSKRM1jIG7lJACwRUtf83Swne3jQgY4kH0HbL/1KqCZ'
        'WQG/NF4vBYQOL6FUzNCIIyBFXx61u2ee0Py2HrPVZqeYX2N9mU8C6++65us84ZF63CFW8sAjvuDOK/m+VxCd8+/GZeeiT6jco6Yn'
        '9QOjUzHcQ+vDVnWGC+35pbmRDh80oGXvGS6wztAM9BnNW0r9lynDN1kX4lus6VmHQI4GUh7AdCmk1vOt31VvJs98w1636YlW4HYw'
        'Ta2ZvhfVvRTr2QTpOSxESbLODtA2tN6M5qwSuB/MDT1BU8CMDdRyz1NvdOQPcRa6UdjL2V2JJxtknov91UtIN27VwT81ZK++qbM4'
        'h/oTmhNLz28gto4FZHZbyESIUBEZtyRo7rfIHPpvuZBQ5YG2pM5eqk/Yie2qYERBrUXnWbefAkhTAHlVCfZdWSFsLGkvljyVrBBH'
        'gWZWuz+leAYjChN+9ImeoKSxFo8gzGCLf6JMtxfaIjEdGzPd96JIgXqk07ceDdzRSbU/w/unliqO2H/+zaJR6/VTHjOvEdPD/EPv'
        '9q/BwhWWZV/NLShxZjAz0Oo2xfFcY6YQ0vadgcUMrZHCnrH6D8Qdw+Caxc/C1Xa0X8kNvN5CxYFlTMgtd6vGyT8G6Xd5B2VTqNfX'
        '3HMvgB6/5x7ouAjsy56h7gka7KVUNYClbqoMKrTuYhh6bxOGgx8p8OZ3n2joI/IrDrsg94r4xZi9fDFq/ba724umddWCshBb2huh'
        '2n0ZYBFJjB7EKvGZpty5WHAEqB66vPnjeVYJoYJJ84VUZVPTdPcUn4LxbhT5wxmLKDsTxIemhx0k4sywss8QAjAURSaIk/5osim/'
        'bDgJNwO8gD8Z9Izw5wVgYT1iJpYScUKAg3oibOm6ku8K52tOdaT68BTSqt03H7tT1Yyrnzvp3VZbI0v86UVlOFfqfhvBy3URNQp/'
        'R1limsdLAUFwZa/D5TC88yklOAceHRgwPVRzKw7H1kM2eCBdMCgRtYesYeCLjbghKue1KNnL4HrOli/TX5YSggGCjNonO2SCinOj'
        'G6o6N9RU6WOA4pcPsbDDKw7ICLMpqpAAg8fwfOLgGCzG2TvH4jlfla/YJ2jdRGXYGYQ0L6A3UneQgV6fn9Ls0LD1kuOM0+XeGwGt'
        'K1BXm3qJNKRhAqsVbhsqXyWvZuuTqC/svTQNiLU5Wsoc0mLUJdibjS9up4WfcB25Bf4O5mtP5yMKuJuVrPvCbgulXAnlBuTet/Yu'
        '2wlkEIYwctxpboGFvVu8kvyIaqh55EQb94KhkOVgu4iVBUyil7oAq86j0z7h477e8oesHu0wZ10ZSEIcqFe3PcTEYak6KNePW1uv'
        'ozw8OTBksyhsUoB2Ani8iinROKJ9u79nLyxyd/bgSMA6Fl66CYBd2El+hxt9XEVH76wFYb/QGuD8dR822N8biFnT9dTs9eAu/K3L'
        '0MhBfOZdvZ7sJMsDzboPIHvG3A6gFQyLHK19O0GVcbqgu73k93ZWDcMMmcHsfGcUAt/gAgI01hwAEN6kU2vcgTxcTpxG051dw2QO'
        'QI1W95Uizt7vwxxwuaznUVLmi4jdNAYypSXqOZm5yHf67Q9rWHz29t1oP3wR+pEZBOyiSzCOurt0tHwgMg+Y3x08bH4MknBl9MAw'
        'JsjyfsD2Mx/Xl7g6f+5/R759UWN/Y/bmNAMbKwzVEP8Dl8RL5Q=='),
    'frontend/src/screens/SectionViewer.tsx': ('fef88388be3dd5f872b6c187fa0d3b01733ced654168a6b9e2c9aca07b946782', 'e34255e047da71c3ad4f73f7312e3ab29c94e79d036f54f659a7a5754b0514c8',
        'eNp1VFFv2zgMfs+v4BnDIBeJjWJvbewMvesBxRVD13YDhqJANZuehTqST5KTGoZ/197vlx1ly4kzYE9RyI8fyY+kxbZW2kIHjcHP'
        'DeoWeii02kLw0XJpLM9eY408s6t/nTe4XIhZxHVRYGYPIQNwDrkV8nXpgLcq41YoOfy545pvzfB8QK6zcjSc0qy0aizqVa62c8Yf'
        'eEwXRTGvxdx7rbXSV+ptCbeK50L+mGMzRTCJ0pr4wXKL5hhp2xop/E6rWhle/YWWi2oe6wAOv4jPzuAeeb5SsmphJ3APqgBbIlh8'
        'I6KSW9hzA7jjVUNJ8kt6ihxlhlA5EZQ2UJEsUKLGCM7iBb4NNeRY8KayUDQyc1LBAw6/XykHahZCtwDIFM2EKhU5JBAEVGJyVJSF'
        'lwfIUz2Ynkf/XOY5qoOSm3JimYY0R+SjFMlhP1gHwyb8g+0FPAW1lyxYUk3Py9H3t7wAKjhJ3bjWp6qm7CWegkz8rhN5/xJCP0u5'
        'Q21c/4lPHuXc8k3kzSYqhMwZ2w38u8gpkSQwthtRPhbsgjCEzeY34dyy1fksneXaLZXLlqkcv9zf/DktCnPqRKYSGbLzkGIo6LD1'
        'bOzQTQVAFMCmut+/95wh5CprtkTk6rqu0D2v2pucef8mMplWVXUjrXJjHoXvl/DkuZae6XnM7bL4poS5Q+k2PASNttES1tPKx+nl'
        'KRbdVRxx05HAYE+6OaoHJe/R6jbpxva8U2OBNitZ2Ht6T8aG7tfp8EOPGrKKG/OJbzEJsMXvWu2D9JtqNExDX8f1AV6ep4/ubOYH'
        's47JeuBL1+4bAlYlHe2N35c+vaLvEhmHw+N1TRMaNncdO3Q6S9H9MRvLL+Vta9sG6SdlSycbzRq+I8pjJdCijeBxum1hoBBvZN6X'
        'hOIHoCOnD6W2JnKJ+ymzT0xDHg/ZbKItrxkzg7DMw6hJ74dXJNkNbXRPtzS9jgV3LzWXWMG7wTNsvd/dDQTjK4AL+io4gQ7sTuUP'
        'qSf77yfQywpbYU86fziBnYhTa9xrXgcu0nXfzzQlbOxrnkxhOLa9jp2FtrVf/A9qkBPu'),
    'frontend/src/styles.css': ('5d4273f421806120367f77a00850892cc3aefc159079557a5f64383837eee89b', '157eed33f99d5a99ce93953500861f64c853e87c3520dcb0cf5b3802e575e0ea',
        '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'
        'uwDp+x8kWtAJ'),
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
