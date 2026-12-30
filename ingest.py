"""Stateless MSIB Batch 4 converter. Spreadsheet row numbers are 1-based."""

import re, math, unicodedata, io, zipfile, uuid, collections, datetime
import openpyxl
from openpyxl.utils.datetime import from_excel

SHEETS = {
    "Master_Dashboard": {
        1: "Email",
        2: "Nama Lengkap",
        3: "Universitas",
        4: "Jenis Program",
        5: "Divisi",
        6: "Prodi",
        7: "Paket Standard",
        10: "Status Tugas 1-10",
        11: "Status Milestone",
        12: "Status Logbook",
        13: "Kelayakan Sertif",
        14: "Status Sistem",
        15: "Proyek Akhir",
    },
    "Master_Logbook": dict(
        enumerate(
            [
                "Timestamp",
                "Nama",
                "Divisi",
                "Paket",
                "Logbook Modul",
                "Upload File Logbook",
            ],
            1,
        )
    ),
    "Master_Milestone": {
        1: "Timestamp",
        2: "Nama Lengkap",
        3: "Email",
        6: "Divisi",
        25: "Kumpulkan Laporan Akhir",
    },
    "Tugas_Basic": dict(
        enumerate(
            [
                "Timestamp",
                "Nama Lengkap",
                "Tugas",
                "Divisi",
                "Link Drive Tugas",
                "Pilihan Paket",
            ],
            1,
        )
    ),
    "Tugas_Berbayar": dict(
        enumerate(
            [
                "Timestamp",
                "Nama Kelompok",
                "Divisi",
                "Tugas",
                "File Tugas",
                "Nama Lengkap Anggota (1)",
                "Nama Lengkap Anggota (2)",
                *[f"Nama Lengkap Anggota {i} (Jika ada)" for i in range(3, 6)],
            ],
            1,
        )
    ),
    "Master_FinPro": {1: "Nama", 2: "Nilai", 3: "Feedback"},
    "Master_Nilai_Non_UT": {2: "Nama", 3: "Kelompok", 4: "Universitas"},
    "Master_Nilai_UT": {3: "Nomor Peserta", 4: "Nama", 7: "Kelas"},
}
for tab in ["Master_Nilai_UT", "Master_Nilai_Non_UT"]:
    SHEETS[tab].update({8 + 2 * i: "Nilai Modul " + str(i + 1) for i in range(10)})
    SHEETS[tab].update({9 + 2 * i: "Feedback" for i in range(9)})
ORDER = [
    "participants",
    "divisions",
    "participant_profiles",
    "task_submissions",
    "task_submission_members",
    "logbooks",
    "milestones",
    "assessments",
    "final_projects",
]


def uid():
    return str(uuid.uuid4())


def clean(v):
    if v is None:
        return ""
    return " ".join(unicodedata.normalize("NFKC", str(v)).split()).strip()


def norm(v):
    return clean(v).casefold()


def email(v):
    s = norm(v)
    return s if re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", s) and len(s) <= 254 else ""


def grade(v):
    try:
        n = float(clean(v).replace(",", "."))
    except (ValueError, TypeError):
        return None
    return n if math.isfinite(n) else None


def module(v):
    s = clean(v)
    m = re.search(r"(?i)(?:modul\s*)?(\d+)(?:\.0)?$", s)
    return "Modul " + str(int(m[1])) if m else s


def div(v):
    s = re.sub(r"(?i)^divisi\s+", "", clean(v))
    return "" if norm(s) in ("belum kumpul tugas", "-", "belum", "none", "n/a") else s


def time(v, epoch):
    if isinstance(v, (int, float)):
        try:
            v = from_excel(v, epoch)
        except (ValueError, OverflowError):
            return None
    if isinstance(v, datetime.datetime):
        return v.isoformat()
    for fmt in (
        "%Y-%m-%d %H:%M:%S",
        "%d/%m/%Y %H:%M:%S",
        "%Y-%m-%dT%H:%M:%S",
        "%d/%m/%Y %H:%M",
    ):
        try:
            return datetime.datetime.strptime(clean(v), fmt).isoformat()
        except ValueError:
            pass
    return None


def book(data):
    if len(data) > 50 * 1024**2:
        raise ValueError("Ukuran maksimum berkas 50 MB.")
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            if (
                len(z.filelist) > 2000
                or sum(o.file_size for o in z.filelist) > 350 * 1024**2
            ):
                raise ValueError("Berkas terlalu besar untuk diproses.")
        w = openpyxl.load_workbook(
            io.BytesIO(data), read_only=True, data_only=True, keep_links=False
        )
    except Exception as exc:
        raise ValueError("Berkas Excel tidak dapat dibuka atau terlalu besar.") from exc
    bad = []
    for name, headers in SHEETS.items():
        if name not in w.sheetnames:
            bad.append(name + " tidak ditemukan")
            continue
        top = next(w[name].iter_rows(max_row=1, max_col=60, values_only=True), [])
        missing = [
            str(k) + " (" + v + ")"
            for k, v in headers.items()
            if len(top) < k or norm(top[k - 1]) != norm(v)
        ]
        if missing:
            bad.append(name + " kolom " + ", ".join(missing))
    if bad:
        w.close()
        raise ValueError("Periksa struktur Excel. " + " · ".join(bad))
    return w


def convert(data, known=()):
    w = book(data)
    try:
        return read_rows(w, known)
    finally:
        w.close()


def read_rows(w, known):
    out = {k: [] for k in ORDER}
    counts = collections.Counter()

    def rows(tab):
        seen = set()
        it = w[tab].iter_rows(max_col=60, values_only=True)
        top = [norm(h) for h in next(it)]
        optional = {
            v: i for i, v in enumerate(top) if v.startswith("email terverifikasi")
        }
        for i, row in enumerate(it, 2):
            if i > 100002:
                raise ValueError("Terlalu banyak baris di " + tab)
            if not any(row):
                continue
            # Dedupe exact copies, including member slots and submission evidence.
            if row in seen:
                counts["duplikat"] += 1
                continue
            seen.add(row)
            get = lambda j: clean(row[j - 1])
            extra = lambda k="": (
                clean(row[optional["email terverifikasi" + k]])
                if "email terverifikasi" + k in optional
                else ""
            )
            yield i, row, get, extra

    emails = collections.defaultdict(set)
    master = list()
    for i, r, g, _ in rows("Master_Dashboard"):
        if not g(2) or not email(g(1)):
            counts["profil_tidak_valid"] += 1
            continue
        emails[email(g(1))].add(norm(g(2)))
        master.append((i, [None] + [g(k) for k in range(1, 16)]))
    if not master:
        raise ValueError("Tidak ada profil dengan email dan nama yang dapat dibaca.")
    existing = {norm(t["verified_email"]): t for t in known}
    identities = {}
    divisions = {}

    def division(v):
        v = div(v)
        if not v:
            return None
        if norm(v) not in divisions:
            divisions[norm(v)] = uid()
            out["divisions"].append(
                dict(division_id=divisions[norm(v)], division_name=v)
            )
        return divisions[norm(v)]

    for i, a in master:
        e = email(a[1])
        name = a[2]
        if (
            len(emails[e]) == 1
            and (e not in existing or norm(existing[e]["full_name"]) == norm(name))
            and e not in identities
        ):
            identities[e] = existing[e]["participant_id"] if e in existing else uid()
            out["participants"].append(
                dict(participant_id=identities[e], full_name=name, verified_email=e)
            )
        pid = identities.get(e)
        out["participant_profiles"].append(
            dict(
                source_row=i,
                participant_id=pid,
                source_name=name,
                source_email=e,
                university=a[3],
                program_type=a[4],
                division_id=division(a[5]),
                study_program=a[6],
                package=a[7],
                task_status=a[10],
                milestone_status=a[11],
                logbook_status=a[12],
                certificate_status=a[13],
                system_status=a[14],
                final_project_info=a[15],
                match_status="matched" if pid else "pending",
            )
        )
    if not identities:
        raise ValueError(
            "Tidak terdapat identitas unik. Periksa nama dan email profil."
        )

    # No identity inference from a name alone. Additional columns require source verification.
    def match(n, e):
        e = email(e)
        pid = identities.get(e) if emails.get(e) == {norm(n)} else None
        return dict(
            source_name=n,
            participant_id=pid,
            match_status="matched" if pid else "pending",
        )

    for tab in (
        "Tugas_Basic",
        "Tugas_Berbayar",
        "Master_Logbook",
        "Master_Milestone",
        "Master_FinPro",
        "Master_Nilai_Non_UT",
        "Master_Nilai_UT",
    ):
        for i, r, g, extra in rows(tab):
            if not g(2) and not g(1) and not g(4):
                continue
            stamp = (
                time(r[0], w.epoch)
                if tab.startswith("Tugas")
                or tab in ("Master_Logbook", "Master_Milestone")
                else None
            )
            if tab.startswith("Tugas"):
                group = tab == "Tugas_Berbayar"
                parts = []
                for k in range(1, 6) if group else [1]:
                    n = g(k + 5) if group else g(2)
                    if norm(n) in ("", "-", "0", "tidak ada", "none", "n/a"):
                        continue
                    parts.append(
                        dict(
                            member_slot=k,
                            **match(n, extra(" " + str(k) if group else "")),
                        )
                    )
                label = module(g(4 if group else 3))
                if not parts or not label:
                    counts["tugas_tidak_lengkap"] += 1
                    continue
                sid = uid()
                out["task_submissions"].append(
                    dict(
                        submission_id=sid,
                        source_row=i,
                        source_sheet=tab,
                        division_id=division(g(3 if group else 4)),
                        task_label=label,
                        submitted_at=stamp,
                        submission_type="Kelompok" if group else "Individu",
                        group_name=g(2) if group else None,
                        package=None if group else g(6),
                        has_file=bool(g(5)),
                    )
                )
                out["task_submission_members"] += [
                    dict(submission_id=sid, **p) for p in parts
                ]
            elif tab == "Master_Logbook":
                if not g(2) or not g(5):
                    counts["logbook_tidak_lengkap"] += 1
                    continue
                out["logbooks"].append(
                    dict(
                        source_row=i,
                        division_id=division(g(3)),
                        module_label=module(g(5)),
                        submitted_at=stamp,
                        package=g(4),
                        has_file=bool(g(6)),
                        **match(g(2), extra()),
                    )
                )
            elif tab == "Master_Milestone":
                if not g(2):
                    continue
                out["milestones"].append(
                    dict(
                        source_row=i,
                        division_id=division(g(6)),
                        submitted_at=stamp,
                        has_final_report=bool(g(25)),
                        source_email=email(g(3)),
                        **match(g(2), g(3)),
                    )
                )
            elif tab == "Master_FinPro":
                if not g(1) or (grade(g(2)) is None and not g(3)):
                    continue
                out["final_projects"].append(
                    dict(
                        source_row=i,
                        score=grade(g(2)),
                        feedback=g(3),
                        **match(g(1), extra()),
                    )
                )
            else:
                ut = tab == "Master_Nilai_UT"
                n = g(4 if ut else 2)
                if not n:
                    continue
                for k in range(10):
                    v = grade(g(8 + k * 2))
                    fb = g(9 + k * 2) if k < 9 else ""
                    if v is None and not fb:
                        continue
                    out["assessments"].append(
                        dict(
                            source_row=i,
                            source_sheet=tab,
                            participant_number=g(3) if ut else None,
                            source_class=g(7) if ut else None,
                            source_group=None if ut else g(3),
                            source_university=None if ut else g(4),
                            module_number=k + 1,
                            score=v,
                            feedback=fb,
                            **match(n, extra()),
                        )
                    )
    counts["menunggu_identitas"] = sum(
        row.get("match_status") == "pending" for rows_ in out.values() for row in rows_
    )
    return out, dict(counts)
