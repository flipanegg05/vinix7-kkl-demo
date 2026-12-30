"""Compute a single, filter-scoped report used by both Streamlit and PDF."""

import pandas as pd
from io import BytesIO
from pathlib import Path
from datetime import datetime, timezone, timedelta
from reportlab.pdfgen.canvas import Canvas
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.lib.utils import simpleSplit
from reportlab.lib.pagesizes import A4
from store import PAGES

NA = "Belum tersedia"


def fmt(x):
    if x is None or pd.isna(x):
        return "—"
    if isinstance(x, str):
        return x
    if int(x) == x:
        return f"{int(x):,}".replace(",", ".")
    return f"{x:.2f}".rstrip("0").rstrip(".").replace(".", ",")


def frame(rows, columns):
    return pd.DataFrame.from_records(rows, columns=columns.split())


def dimension(s):
    return s.fillna("").astype(str).str.strip().replace("", NA)


def parts(d):
    div = {e["division_id"]: e["division_name"] for e in d.get("divisions", [])}
    p = frame(
        d.get("participant_profiles", []),
        "participant_id source_name university study_program division_id program_type package task_status logbook_status milestone_status certificate_status source_row",
    )
    p = p[p.participant_id.notna()].sort_values("source_row").copy()
    for src, target in [
        ("university", "Universitas"),
        ("program_type", "Program"),
        ("package", "Paket"),
        ("study_program", "Prodi"),
    ]:
        p[target] = dimension(p[src])
    p["Divisi"] = dimension(p.division_id.map(div))
    return div, p


def select(data, filters):
    for k, v in filters.items():
        if v is not None and k in data:
            data = data[data[k] == v]
    return data.copy()


def taskframe(d, div):
    rows = []
    for t, key, typ in [
        ("task_submissions", "task_label", None),
        ("logbooks", "module_label", "Logbook"),
    ]:
        for r in d.get(t, []):
            rows.append(
                [
                    r.get(key),
                    typ or r["submission_type"],
                    div.get(r["division_id"]),
                    r.get("package"),
                    r.get("submitted_at"),
                ]
            )
    f = pd.DataFrame(rows, columns=["Modul", "Jenis", "Divisi", "Paket", "Waktu"])
    for col in ("Paket", "Divisi"):
        f[col] = dimension(f[col])
    return f


def scores(d, p):
    f = frame(d["assessments"], "participant_id module_number source_sheet score")
    f["Nilai"] = pd.to_numeric(f.score, errors="coerce")
    f["Modul"] = "Modul " + f.module_number.astype(str)
    f["Kelompok"] = f.source_sheet.map(
        {"Master_Nilai_UT": "UT", "Master_Nilai_Non_UT": "Non-UT"}
    )
    f["Divisi"] = dimension(
        f.participant_id.map(
            p.drop_duplicates("participant_id", keep="last").set_index(
                "participant_id"
            )["Divisi"]
        )
    )
    return f


def dimensions(page, d):
    div, p = parts(d)
    if page == 4:
        return taskframe(d, div), ["Modul", "Divisi", "Jenis", "Paket"]
    if page == 6:
        return scores(d, p), ["Modul", "Kelompok", "Divisi"]
    if page == 5:
        p["Milestone"] = dimension(p.milestone_status)
        return p, ["Divisi", "Milestone"]
    return p, (
        ["Divisi", "Paket", "Program"]
        if page == 1
        else ["Universitas", "Divisi", "Program", "Prodi", "Paket"]
    )


def modsort(df):
    if df.empty:
        return df
    return df.sort_values(
        "Modul",
        key=lambda x: pd.to_numeric(
            x.str.extract(r"(\d+)", expand=False), errors="coerce"
        ),
    )


def counts(df, k):
    return df[k].value_counts().rename_axis(k).reset_index(name="Jumlah")


def build(page, d, filters=None):
    filters = filters or {}
    data, _ = dimensions(page, d)
    sub = select(data, filters)
    tables = {}
    notes = []
    detail = None
    if page in (1, 3, 5):
        n = len(sub)
        sub = sub.drop_duplicates("participant_id", keep="last").copy()
        if n != len(sub):
            notes.append(
                "Untuk profil berulang digunakan baris terakhir per identitas dalam pilihan ini."
            )
    if page == 1:
        cert = dimension(sub.certificate_status)
        sub["Status"] = cert.map(
            lambda v: {
                "layak sertifikat": "Layak",
                "layak": "Layak",
                "belum layak": "Belum layak",
            }.get(v.lower(), v)
        )
        kpis = {
            "Partisipan unik": len(sub),
            "Divisi": sub.loc[sub.Divisi != NA, "Divisi"].nunique(),
            "Layak mendapat sertifikat": (sub.Status == "Layak").sum(),
        }
        tables["Progres kegiatan"] = pd.DataFrame(
            {
                "Kegiatan": ["Tugas", "Logbook", "Milestone"],
                "Selesai": [
                    int(dimension(sub[c]).str.lower().eq("selesai").sum())
                    for c in ("task_status", "logbook_status", "milestone_status")
                ],
            }
        )
        tables["Kelayakan sertifikat"] = counts(sub, "Status")
    elif page == 3:
        kpis = {
            "Partisipan unik": len(sub),
            "Universitas": sub.loc[sub.Universitas != NA, "Universitas"].nunique(),
            "Program studi": sub.loc[sub.Prodi != NA, "Prodi"].nunique(),
        }
        for k in ("Divisi", "Universitas", "Program", "Prodi", "Paket"):
            tables["Distribusi per " + k.lower()] = counts(sub, k)
        detail = sub[
            ["source_name", "Divisi", "Universitas", "Prodi", "Paket", "Program"]
        ].rename(columns={"source_name": "Nama"})
    elif page == 4:
        types = ["Individu", "Kelompok", "Logbook"]
        kpis = {
            ("Tugas " + v.lower() if v != "Logbook" else v): int((sub.Jenis == v).sum())
            for v in types
        }
        grouped = (
            sub.groupby(["Modul", "Jenis"])
            .size()
            .unstack(fill_value=0)
            .reindex(columns=types, fill_value=0)
            .reset_index()
        )
        tables["Pengumpulan per modul"] = modsort(grouped)
        tables["Pengumpulan per divisi"] = counts(sub, "Divisi")
        notes.append(
            "Satu tugas kelompok dihitung sekali. Paket yang tidak tercatat dikelompokkan sebagai belum tersedia."
        )
    elif page == 5:
        m = frame(d["milestones"], "participant_id has_final_report")
        fin = frame(d["final_projects"], "participant_id score source_row")
        if any(v is not None for v in filters.values()):
            m = m[m.participant_id.isin(sub.participant_id)]
            fin = fin[fin.participant_id.isin(sub.participant_id)]
        fin["Nilai"] = pd.to_numeric(fin.score, errors="coerce")
        kpis = {
            "Pengumpul milestone unik": m.participant_id.nunique(),
            "Proyek dengan nilai": fin.Nilai.count(),
            "Rata-rata nilai proyek": fin.Nilai.mean(),
        }
        tables["Status milestone"] = counts(sub, "Milestone")
        tables["Laporan akhir"] = pd.DataFrame(
            {
                "Status": ["Tersedia", "Belum tersedia"],
                "Catatan": [
                    int(m.has_final_report.sum()),
                    int((m.has_final_report == False).sum()),
                ],
            }
        )
        sub["Laporan akhir"] = (
            sub.participant_id.map(m.groupby("participant_id").has_final_report.any())
            .map({True: "Tersedia", False: NA})
            .fillna("—")
        )
        sub["Nilai proyek"] = sub.participant_id.map(
            fin.sort_values("source_row")
            .drop_duplicates("participant_id", keep="last")
            .set_index("participant_id")
            .Nilai
        )
        detail = sub[
            ["source_name", "Divisi", "Milestone", "Laporan akhir", "Nilai proyek"]
        ].rename(columns={"source_name": "Nama"})
        if fin.participant_id.isna().sum():
            notes.append(
                "Rata-rata program mencakup nilai tanpa pemetaan. Rincian pribadi hanya memuat catatan yang telah dipetakan."
            )
        if sub.empty and not fin.empty:
            sub = fin
    elif page == 6:
        valid = sub.dropna(subset=["Nilai"])
        kpis = {
            "Nilai valid": len(valid),
            "Modul dinilai": valid.Modul.nunique(),
            "Rata-rata nilai": valid.Nilai.mean(),
        }
        stats = (
            sub.groupby("Modul")["Nilai"]
            .agg(["mean", "count"])
            .reset_index()
            .rename(columns={"mean": "Rata-rata", "count": "Nilai valid"})
        )
        tables["Nilai per modul"] = modsort(stats.round(2))
        tables["Distribusi nilai"] = (
            valid.groupby("Nilai").size().reset_index(name="Frekuensi")
        )
        notes.append(
            "Rata-rata menggunakan catatan numerik, termasuk nol. Nilai kosong tidak dihitung."
        )
    else:
        raise ValueError("Modul tidak valid.")
    return dict(
        title=PAGES[page],
        filters={k: v for k, v in filters.items() if v is not None},
        kpis=kpis,
        tables=tables,
        notes=notes,
        detail=detail,
        empty=sub.empty,
    )


def pdf(report, demo=False):
    if report["empty"]:
        raise ValueError("Data belum tersedia")
    base = Path(__file__).parent / "assets"
    for f, n in [("Vinix", "400Regular"), ("VinixB", "700Bold")]:
        if f not in pdfmetrics.getRegisteredFontNames():
            pdfmetrics.registerFont(TTFont(f, str(base / ("Inter_" + n + ".ttf"))))
    buf = BytesIO()
    c = Canvas(buf, pagesize=A4)
    W, H = A4
    c.setTitle("VINIX7 | " + report["title"])
    B = "#07358F"
    N = "#12213D"
    G = "#51617A"
    Y = "#FFDA54"

    def draw(x, y, s, size=10, color=N, b=False, right=False):
        c.setFillColor(color)
        c.setFont("VinixB" if b else "Vinix", size)
        (c.drawRightString if right else c.drawString)(x, H - y, str(s))

    def rect(x, y, w, h, color, r=0):
        c.setFillColor(color)
        c.roundRect(x, H - y - h, w, h, r, stroke=0, fill=1)

    def head():
        draw(38, 50, "VINIX", 19, B, True)
        draw(38 + pdfmetrics.stringWidth("VINIX", "VinixB", 19), 50, "7", 19, Y, True)
        draw(
            W - 38,
            48,
            "MSIB Batch 4   /   "
            + (
                "Data aktual dianonimkan"
                if report.get("anonymous")
                else ("Data sintetis" if demo else "PT Vinix Seven Aurum")
            ),
            10,
            G,
            right=True,
        )
        rect(38, 63, W - 76, 2, B)
        draw(38, 94, report["title"], 19, N, True)
        draw(
            38,
            815,
            datetime.now(timezone(timedelta(hours=7))).strftime("%d/%m/%Y   %H.%M WIB"),
            9,
            G,
        )
        draw(
            W - 38,
            815,
            "Halaman " + str(report.get("page_number", c.getPageNumber())),
            9,
            G,
            right=True,
        )
        return 116

    y = head()
    labels = (
        "   /   ".join(f"{k} = {v}" for k, v in report["filters"].items())
        or "Semua data dalam cakupan program"
    )
    for s in simpleSplit(labels, "Vinix", 10, W - 78):
        draw(38, y, s, 10, G)
        y += 15
    y += 6
    for i, (k, v) in enumerate(report["kpis"].items()):
        x = 38 + i * 176
        rect(x, y, 167, 65, B if not i else "#F1F5FB", 9)
        draw(x + 10, y + 20, k, 9, "#FFFFFF" if not i else G)
        draw(x + 10, y + 49, fmt(v), 19, "#FFFFFF" if not i else B, True)
    y += 83
    if report["title"] == "Overview":
        progress = report["tables"]["Progres kegiatan"]
        count = next(iter(report["kpis"].values()))
        eligible = report["kpis"]["Layak mendapat sertifikat"]
        rect(38, y, 519, 149, "#F5F7FB", 9)
        draw(53, y + 23, "Penyelesaian kegiatan", 10, N, True)
        for j, (label, num) in enumerate(progress.itertuples(index=False, name=None)):
            ty = y + 50 + j * 33
            draw(53, ty, label, 9, G)
            rect(118, ty - 8, 175, 9, "#DFE7F5", 3)
            if num and count:
                rect(118, ty - 8, max(2, 175 * num / count), 9, B, 2)
            draw(336, ty, fmt(num), 9, N, True, True)
        rect(362, y + 16, 1, 117, "#DFE7F5")
        draw(380, y + 24, "Kelayakan sertifikat", 10, N, True)
        rate = eligible / count if count else 0
        c.setFillColor("#DBE5F8")
        c.circle(456, H - y - 84, 42, stroke=0, fill=1)
        if rate:
            c.setFillColor(B)
            c.wedge(
                414, H - y - 126, 498, H - y - 42, 90, -360 * rate, stroke=0, fill=1
            )
        c.setFillColor("#F5F7FB")
        c.circle(456, H - y - 84, 31, stroke=0, fill=1)
        pct = (
            f"{rate:.2%}".replace(".", ",")
            if report.get("anonymous")
            else f"{rate:.0%}"
        )
        draw(
            456 - pdfmetrics.stringWidth(pct, "VinixB", 15) / 2,
            y + 88,
            pct,
            15,
            B,
            True,
        )
        y += 166
    for title, table in report["tables"].items():
        if table.empty:
            continue
        n = len(table.columns)
        widths = [300, W - 376] if n == 2 else [(W - 76) / n] * n

        def hdr(y):
            draw(38, y + 14, title, 12, N, True)
            rect(38, y + 25, W - 76, 24, "#E8EFFB")
            x = 38
            for k, w in zip(table.columns, widths):
                draw(x + 7, y + 41, k, 9, B, True)
                x += w
            return y + 49

        if y > 707:
            c.showPage()
            y = head()
        y = hdr(y)
        for j, row in enumerate(table.itertuples(index=False, name=None)):
            lines = [
                simpleSplit(fmt(s), "Vinix", 9, w - 15) for s, w in zip(row, widths)
            ]
            h = 12 * max([1] + [len(l) for l in lines]) + 10
            if y + h > 785:
                c.showPage()
                y = hdr(head())
            if j % 2:
                rect(38, y, W - 76, h, "#F6F8FB")
            x = 38
            for l, w in zip(lines, widths):
                for k, s in enumerate(l):
                    draw(x + 7, y + 15 + 12 * k, s, 9)
                x += w
            y += h
        y += 16
    for note in report["notes"]:
        for s in simpleSplit(note, "Vinix", 9, W - 76):
            if y > 777:
                c.showPage()
                y = head()
            draw(38, y + 10, s, 9, G)
            y += 14
    c.save()
    return buf.getvalue()
