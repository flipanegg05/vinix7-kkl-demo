from pathlib import Path
from html import escape as esc
import re
import pandas as pd
import plotly.graph_objects as go
import streamlit as st
from store import Supa, MENU, ROLES, PAGES, prepare
from reporting import dimensions, build, fmt, pdf, parts, taskframe, modsort
from ingest import email, book

BLUE = "#07358F"
GOLD = "#FFDA54"
NAVY = "#12213D"
GREY = "#51617A"
BASE = Path(__file__).parent
LOGO = '<div class="v-logo">VINIX<span>7</span></div>'
ICONS = [
    "",
    "space_dashboard",
    "upload_file",
    "group",
    "assignment",
    "flag",
    "bar_chart",
    "description",
    "person",
    "manage_accounts",
]


def wave(gold=False):
    return (
        '<svg class="v-wave" viewBox="0 0 560 280" preserveAspectRatio="none" aria-hidden="true">'
        + "".join(
            f'<path d="M -30 {245 + i * 2} C 180 {370 - i * 9},280 {5 + i * 9},600 {12 - i * 3}" fill="none" stroke="{GOLD if gold and 15 < i < 24 else "#FFFFFF"}" stroke-opacity="{0.95 if gold and 15 < i < 24 else 0.24}" stroke-width="1.1"/>'
            for i in range(42)
        )
        + "</svg>"
    )


def subtitle(s):
    st.html('<div class="v-subtitle">' + esc(s) + "</div>")


def kpis(items):
    shapes = [
        "M4 17v-4m6 4V6m6 11v-7M2 21h19",
        "M2 8l10-5 10 5-10 5z M2 13l10 5 10-5 M2 17l10 5 10-5",
        "M4 12l5 5 11-12",
    ]
    panels = []
    for i, (k, v) in enumerate(items.items()):
        ico = f'<span class="v-ico"><svg width="21" height="21" viewBox="0 0 24 24"><path d="{shapes[i]}" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"/></svg></span>'
        panels.append(
            f"<section>{wave() if i == 0 else ''}{ico}<label>{esc(k)}</label><strong>{esc(fmt(v))}</strong></section>"
        )
    st.html('<div class="v-kpi">' + "".join(panels) + "</div>")


def display(df):
    if df is None or df.empty:
        st.info("Belum ada data yang dapat ditampilkan.")
        return
    st.dataframe(
        df, hide_index=True, width="stretch", height=min(440, 38 + 35 * len(df))
    )


def chart(df, kind="bar", index=1):
    if df.empty:
        st.info("Data belum tersedia.")
        return
    data = df.dropna(subset=[df.columns[index]]).head(12)
    if data.empty:
        st.info("Belum ada nilai yang tersedia.")
        return
    x = data.iloc[:, 0].astype(str).tolist()
    v = data.iloc[:, index].tolist()
    if kind == "pie":
        colors = [{"Layak": BLUE, "Belum layak": GOLD}.get(k, "#C9D8F3") for k in x]
        fig = go.Figure(
            go.Pie(
                labels=x,
                values=v,
                hole=0.73,
                sort=False,
                marker=dict(colors=colors, line=dict(color="white", width=3)),
                textinfo="none",
                hovertemplate="%{label} • %{value}<extra></extra>",
            )
        )
        pct = 100 * sum(n for n, k in zip(v, x) if k == "Layak") / max(1, sum(v))
        fig.add_annotation(
            x=0.5,
            y=0.5,
            text=f'<b>{pct:.0f}%</b><br><span style="font-size:13px">Layak</span>',
            font_size=23,
            showarrow=False,
        )
        fig.update_layout(
            legend=dict(orientation="h", y=-0.05, x=0.5, xanchor="center")
        )
    else:
        fig = go.Figure(
            go.Bar(
                x=x,
                y=v,
                marker_color=[BLUE, "#3963AA", "#708FC7"] if len(v) == 3 else BLUE,
                text=[fmt(j) for j in v],
                textposition="outside",
                cliponaxis=False,
                hovertemplate="%{x} • %{y}<extra></extra>",
            )
        )
        fig.update_layout(bargap=0.46, barcornerradius=7, showlegend=False)
        fig.update_xaxes(type="category", automargin=True)
        fig.update_yaxes(rangemode="tozero", gridcolor="#E4E9F2", automargin=True)
    fig.update_layout(
        height=282,
        margin=dict(l=10, r=12, t=30, b=15),
        font=dict(size=13, color=NAVY),
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
    )
    st.plotly_chart(fig, theme=None, width="stretch", config={"displayModeBar": False})


def render(rep):
    if rep["empty"]:
        st.info("Belum ada data untuk pilihan ini. Coba ubah filter.")
        return
    kpis(rep["kpis"])
    for note in rep["notes"]:
        st.caption(note)
    tables = list(rep["tables"].items())
    for j, (title, df) in enumerate(tables):
        if j % 2 == 0:
            col = st.columns(2) if j + 1 < len(tables) else [st.container()]
        with col[j % 2], st.container(border=True):
            subtitle(title)
            if title == "Kelayakan sertifikat":
                chart(df, "pie")
            elif title == "Pengumpulan per modul":
                display(df)
            elif title == "Nilai per modul":
                chart(df)
                display(df)
            elif title in (
                "Progres kegiatan",
                "Distribusi per divisi",
                "Status milestone",
                "Pengumpulan per divisi",
            ):
                chart(df)
                if len(df) > 12:
                    st.caption("Grafik menampilkan 12 kategori teratas.")
                    display(df)
            else:
                display(df)
    if rep["detail"] is not None:
        with st.expander("Rincian partisipan"):
            display(rep["detail"])


def key_sort(s):
    return [int(v) if v.isdigit() else v.lower() for v in re.split(r"(\d+)", str(s))]


def reset_filters(prefix):
    for k in list(st.session_state):
        if k.startswith(prefix):
            del st.session_state[k]


def filters(page, d, prefix):
    frame, cols = dimensions(page, d)
    response = {}
    ui = st.columns([1] * len(cols) + [0.78], vertical_alignment="bottom")
    for j, name in enumerate(cols):
        opts = sorted(frame[name].dropna().unique().tolist(), key=key_sort)
        response[name] = ui[j].selectbox(
            name,
            [None] + opts,
            format_func=lambda v, n=name: "Semua " + n.lower() if v is None else str(v),
            key=prefix + name,
            label_visibility="collapsed",
        )
    ui[-1].button(
        "Atur ulang",
        icon=":material/restart_alt:",
        type="tertiary",
        key="reset" + prefix,
        on_click=reset_filters,
        args=(prefix,),
    )
    return response


def project_config():
    cfg = st.secrets.to_dict()
    key = cfg["SUPABASE_KEY"]
    if not key.startswith("sb_publishable_"):
        raise KeyError("Gunakan publishable key.")
    return cfg["SUPABASE_URL"], key


@st.cache_data(ttl=90, show_spinner=False)
def auth_available():
    """Check the public Auth endpoint without sending any account information."""
    import httpx

    try:
        url, key = project_config()
        response = httpx.get(
            url.rstrip("/") + "/auth/v1/settings",
            headers={"apikey": key},
            timeout=4.0,
            follow_redirects=False,
        )
        if response.status_code != 200:
            return False
        settings = response.json()
        return isinstance(settings, dict) and "external" in settings
    except (KeyError, FileNotFoundError, ValueError, httpx.HTTPError):
        return False


def login():
    left, right = st.columns([1.1, 1], gap="large", vertical_alignment="center")
    with left:
        st.html(
            f'<div class="v-hero">{LOGO}{wave(True)}<strong>Pelaporan<br>program magang</strong><small>PT Vinix Seven Aurum</small></div>'
        )
    with right, st.form("login", clear_on_submit=True):
        st.title("Masuk ke akun")
        st.caption("Demo MSIB Batch 4 · Data sintetis. Gunakan akun uji yang terdaftar.")
        if not auth_available():
            st.warning("Koneksi ke layanan masuk belum terkonfirmasi. Jika gagal masuk, coba lagi sebentar lagi.")
        m = st.text_input("Email", placeholder="Alamat email terdaftar")
        password = st.text_input("Kata sandi", type="password")
        if st.form_submit_button("Masuk", type="primary", width="stretch"):
            try:
                if not email(m) or not password:
                    raise PermissionError()
                st.session_state.db = Supa(
                    *project_config(),
                    email(m),
                    password,
                )
                st.rerun()
            except (KeyError, FileNotFoundError):
                st.error(
                    "Konfigurasi Supabase belum tersedia. Periksa Secrets aplikasi."
                )
            except Exception:
                st.error(
                    "Masuk gagal. Periksa email, kata sandi, status akun, atau koneksi."
                )


def logout(db):
    try:
        db.close()
    except Exception:
        pass
    st.session_state.clear()
    st.rerun()


def goto(i):
    st.session_state.page = i


def upload(db):
    with st.container(border=True):
        subtitle("Impor data program")
        st.warning("Proyek pengujian. Gunakan berkas sintetis saja. Jangan unggah data asli partisipan.")
        file = st.file_uploader(
            "Pilih berkas Excel MSIB Batch 4", type=["xlsx"], key="xlsx"
        )
        if file:
            raw = file.getvalue()
            try:
                w = book(raw)
                w.close()
            except Exception as e:
                st.error(
                    str(e) if type(e) == ValueError else "Gagal memeriksa struktur."
                )
                return
            st.success("Delapan lembar kerja dan kolom wajib ditemukan.")
            if st.button(
                "Proses dan perbarui data",
                type="primary",
                icon=":material/cloud_upload:",
            ):
                bar = st.progress(
                    0.0, text="Membersihkan data dan mencocokkan identitas…"
                )
                try:
                    rows, counts = prepare(
                        raw, db.get("participants"), db.get("divisions")
                    )
                    db.upload(
                        rows,
                        Path(file.name).name,
                        lambda v: bar.progress(v, text="Menyimpan hasil pengolahan…"),
                    )
                    st.success(
                        f"Versi baru aktif. {len(rows['participants']):,} identitas unik, {counts['menunggu_identitas']:,} catatan menunggu pemetaan."
                    )
                    st.caption(
                        "Ringkasan pemeriksaan (baris atau catatan per kategori)"
                    )
                    display(
                        pd.DataFrame(
                            [
                                {
                                    "Kategori": k.replace("_", " ").capitalize(),
                                    "Jumlah": v,
                                }
                                for k, v in counts.items()
                            ]
                        )
                    )
                except Exception:
                    st.error(
                        "Impor tidak dapat dikonfirmasi. Periksa versi aktif dan isi berkas sebelum mencoba lagi."
                    )
                finally:
                    bar.empty()
    with st.container(border=True):
        subtitle("Riwayat impor")
        h = pd.DataFrame(db.get("dataset_imports"))
        if h.empty:
            st.info("Belum ada impor.")
            return
        h = h.sort_values("uploaded_at", ascending=False)
        h["uploaded_at"] = (
            pd.to_datetime(h.uploaded_at, utc=True, format="mixed")
            .dt.tz_convert("Asia/Jakarta")
            .dt.strftime("%d/%m/%Y %H:%M")
        )
        display(
            h[["file_name", "uploaded_at", "import_status"]].rename(
                columns={
                    "file_name": "Berkas",
                    "uploaded_at": "Waktu (WIB)",
                    "import_status": "Status",
                }
            )
        )
        if not db.demo:
            for row in h[
                (h.uploaded_by == db.id) & (h.import_status == "staging")
            ].to_dict("records"):
                st.caption(
                    "Impor belum aktif. Hanya batalkan bila proses unggah sudah berhenti."
                )
                if st.button(
                    "Batalkan impor " + row["uploaded_at"],
                    key="cancel_" + row["import_id"],
                ):
                    save(
                        lambda: db.rpc(
                            "finish", version_id=row["import_id"], activate=False
                        )
                    )


def personal(d):
    divisions, p = parts(d)
    if p.empty:
        st.info(
            "Profil belum dipetakan atau data belum tersedia. Hubungi Admin program."
        )
        return
    rec = p.iloc[-1]
    st.html(
        f'<div class="v-profile">{wave()}<b>{esc(rec.source_name)}</b><br>{esc(rec.Universitas)} &nbsp; / &nbsp; {esc(rec.Divisi)} &nbsp; / &nbsp; {esc(rec.Paket)}</div>'
    )
    f = taskframe(d, divisions)
    kpis(
        {
            "Tugas individu": sum(f.Jenis == "Individu"),
            "Tugas kelompok": sum(f.Jenis == "Kelompok"),
            "Logbook": sum(f.Jenis == "Logbook"),
        }
    )
    st.caption(
        "Hanya catatan yang berhasil dipetakan. Angka nol berarti belum ada catatan terhubung."
    )
    left, right = st.columns(2)
    with left, st.container(border=True):
        subtitle("Progres kegiatan")
        display(
            pd.DataFrame(
                {
                    "Kegiatan": ["Tugas", "Logbook", "Milestone", "Sertifikat"],
                    "Status": [
                        rec.task_status,
                        rec.logbook_status,
                        rec.milestone_status,
                        rec.certificate_status,
                    ],
                }
            )
        )
        st.caption(
            "Laporan akhir tersedia"
            if any(v["has_final_report"] for v in d["milestones"])
            else "Laporan akhir belum tersedia atau belum terpetakan."
        )
        if not f.empty:
            display(modsort(f)[["Modul", "Jenis", "Waktu"]])
    with right, st.container(border=True):
        subtitle("Nilai pribadi")
        grades = [
            {
                "Komponen": "Modul " + str(a["module_number"]),
                "Nilai": a["score"],
                "Umpan balik": a["feedback"],
            }
            for a in sorted(d["assessments"], key=lambda a: a["module_number"])
        ]
        grades += [
            {
                "Komponen": "Final project",
                "Nilai": a["score"],
                "Umpan balik": a["feedback"],
            }
            for a in d["final_projects"]
        ]
        display(pd.DataFrame(grades))
        st.caption("Nilai yang belum dipetakan tidak dihitung sebagai nol.")


def save(action):
    try:
        action()
    except Exception:
        st.error(
            "Perubahan ditolak. Periksa akun Auth terkonfirmasi, peran, dan kecocokan identitas."
        )
        return
    st.session_state.flash = "Perubahan berhasil disimpan."
    st.rerun()


def admin(db):
    people = db.get("users")
    persons = db.get("participants")
    users = {r["email"]: r for r in people}
    identities = {p["verified_email"]: p for p in persons}
    a, b, c = st.tabs(["Akun dan peran", "Identitas partisipan", "Pemetaan mentor"])
    with a:
        subtitle("Daftar pengguna")
        s = st.text_input(
            "Cari email",
            placeholder="Cari email pengguna",
            label_visibility="collapsed",
        )
        display(
            pd.DataFrame(
                [
                    {
                        "Email": p["email"],
                        "Peran": ROLES[p["role_id"]],
                        "Status": "Aktif" if p["is_active"] else "Nonaktif",
                    }
                    for p in people
                    if s.lower() in p["email"].lower()
                ]
            )
        )
        if not db.demo:
            st.caption(
                "Akun baru harus sudah terdaftar dengan email terkonfirmasi di Supabase Auth. Admin tidak dapat mengubah akunnya sendiri."
            )
        choice = st.selectbox(
            "Tambah atau ubah akun",
            ["Tambah akun"]
            + sorted([k for k, u in users.items() if u["user_id"] != db.id]),
        )
        old = users.get(choice, {})
        with st.form("edit" + choice):
            mail = st.text_input(
                "Email akun", value=old.get("email", ""), disabled=bool(old)
            )
            rid = st.selectbox(
                "Peran",
                list(ROLES),
                format_func=ROLES.get,
                index=old.get("role_id", 5) - 1,
            )
            enabled = st.checkbox("Akun aktif", value=old.get("is_active", True))
            if st.form_submit_button("Simpan akun", type="primary"):
                if not email(mail) or not old and email(mail) in users:
                    st.error("Periksa email atau pilih akun yang sudah terdaftar.")
                else:
                    save(
                        lambda: db.account(
                            email(mail),
                            rid,
                            enabled,
                            old.get("participant_id") if rid == 5 else None,
                        )
                    )
    with b:
        opts = sorted(k for k, u in users.items() if u["role_id"] == 5)
        if opts:
            mail = st.selectbox("Akun partisipan", opts)
            user = users[mail]
            p = identities.get(mail)
            if p:
                st.text(p["full_name"] + " · " + mail)
                st.caption("Terhubung" if user["participant_id"] else "Belum terhubung")
                yes = st.checkbox(
                    "Nama dan email telah saya verifikasi.", key="verify" + mail
                )
                if st.button("Hubungkan identitas", disabled=not yes, type="primary"):
                    save(
                        lambda: db.account(
                            mail, 5, user["is_active"], p["participant_id"]
                        )
                    )
            else:
                st.info("Email yang sama belum ditemukan pada data identitas.")
            if user["participant_id"] and st.button("Lepaskan pemetaan"):
                save(lambda: db.account(mail, 5, user["is_active"], None))
        else:
            st.info("Belum ada akun partisipan.")
    with c:
        mentors = sorted(k for k, u in users.items() if u["role_id"] == 4)
        if not mentors or not persons:
            st.info("Tambahkan akun Mentor dan impor data partisipan terlebih dahulu.")
            return
        m = st.selectbox("Akun mentor", mentors)
        mid = users[m]["user_id"]
        assigned = {
            a["participant_id"]
            for a in db.get("mentor_assignments")
            if a["mentor_user_id"] == mid and a["is_active"]
        }
        st.caption(f"{len(assigned)} partisipan bimbingan aktif")
        who = st.selectbox(
            "Partisipan",
            sorted(identities),
            format_func=lambda v: identities[v]["full_name"] + " · " + v,
        )
        pid = identities[who]["participant_id"]
        on = pid in assigned
        if st.checkbox("Saya sudah memeriksa hubungan bimbingan.", key="rel" + m + pid):
            if st.button(
                "Nonaktifkan bimbingan" if on else "Aktifkan bimbingan", type="primary"
            ):
                save(lambda: db.assign(mid, pid, not on))
        display(
            pd.DataFrame(
                [
                    {"Nama": p["full_name"], "Email": p["verified_email"]}
                    for p in persons
                    if p["participant_id"] in assigned
                ]
            )
        )


def reports(db, page):
    generator = page == 7
    allowed = [1, 3, 4, 5, 6]
    module = (
        st.selectbox(
            "Modul pelaporan",
            allowed,
            format_func=PAGES.__getitem__,
            index=allowed.index(st.session_state.get("selected_module", 1)),
            key="export_module",
        )
        if generator
        else page
    )
    data = db.read(module)
    if not db.demo and getattr(db, "synthetic", False):
        st.info("Simulasi sintetis · Data uji ini tidak mewakili hasil aktual program.")
    if not data:
        st.info("Belum ada dataset aktif.")
        return
    if page == 4:
        st.caption(
            "Angka pengumpulan menghitung catatan per modul. Data tanpa pemetaan hanya tersedia di tingkat program."
        )
    if (
        page == 6
        and data.get("assessments")
        and all(not v.get("participant_id") for v in data["assessments"])
    ):
        st.info(
            "Nilai belum terpetakan dengan profil. Filter divisi belum dapat memisahkan nilai per divisi."
        )
    prefix = "fl_" + str(module) + "_"
    f = filters(module, data, prefix)
    r = build(module, data, f)
    if generator:
        subtitle("Pratinjau laporan • " + r["title"])
        if not r["empty"]:
            if st.checkbox(
                "Saya telah memeriksa modul dan filter.",
                key="approve"
                + str(module)
                + str(f)
                + str(r["kpis"])
                + str(db.active())
                + str(db.id),
            ):
                st.download_button(
                    "Unduh laporan PDF",
                    pdf(r, db.demo or getattr(db, "synthetic", False)),
                    file_name=f"VINIX7_{r['title'].replace(' ', '_')}.pdf",
                    mime="application/pdf",
                    type="primary",
                    icon=":material/download:",
                    on_click="ignore",
                )
        r["detail"] = None
    render(r)


def shortcut(page):
    st.session_state.selected_module = page
    st.session_state.pop("export_module", None)
    goto(7)


def run():
    st.set_page_config(
        page_title="VINIX7 • Pelaporan Magang",
        page_icon="📊",
        layout="wide",
        initial_sidebar_state="expanded",
    )
    st.html("<style>" + (BASE / "theme.css").read_text(encoding="utf-8") + "</style>")
    state = st.session_state
    if "db" not in state:
        login()
        return
    else:
        db = state.db
    try:
        me = db.me()
    except Exception:
        try:
            db.close()
        except Exception:
            pass
        state.clear()
        st.warning(
            "Sesi tidak tersedia atau akun telah dinonaktifkan. Silakan masuk kembali."
        )
        st.button("Kembali ke login")
        return
    role = me["role_id"]
    access_signature = (db.id, role, me.get("participant_id"))
    if state.get("access_signature") != access_signature:
        for k in list(state):
            if k.startswith(("fl_", "approve", "edit", "verify", "rel")) or k in (
                "page",
                "export_module",
                "selected_module",
                "xlsx",
                "flash",
            ):
                state.pop(k, None)
        state.access_signature = access_signature
    menu = MENU[role]
    page = state.get("page", menu[0])
    if page not in menu:
        page = menu[0]
    with st.sidebar:
        st.html(
            '<div class="v-brand">' + LOGO + "<small>Pelaporan Magang</small></div>"
        )
        for name, ids in [
            ("Pelaporan", [1, 3, 4, 5, 6]),
            ("Pengelolaan", [2, 7, 9]),
            ("Akun saya", [8]),
        ]:
            if set(menu) & set(ids):
                st.html('<div class="v-label">' + name.upper() + "</div>")
                for i in ids:
                    if i in menu:
                        st.button(
                            PAGES[i],
                            icon=f":material/{ICONS[i]}:",
                            width="stretch",
                            key=f"menu{i}",
                            type="primary" if i == page else "secondary",
                            on_click=goto,
                            args=(i,),
                        )
        st.divider()
        if st.button(
            "Keluar",
            icon=":material/logout:",
            width="stretch",
        ):
            logout(db)
    scope = {1: "Akses pengguna", 4: "Partisipan bimbingan", 5: "Data pribadi"}.get(
        role, "Seluruh program"
    )
    ini = ["", "A", "DA", "PM", "M", "P"][role]
    st.html(
        f'<div class="v-top"><div><b>MSIB Batch 4</b><i>›</i>{scope}</div><div><strong>{ROLES[role]}</strong><span>{ini}</span></div></div>'
    )
    a, b = st.columns([3, 1], vertical_alignment="center")
    a.html(f'<div class="v-title">{PAGES[page]}</div>')
    if page in [1, 3, 4, 5, 6] and 7 in menu:
        b.button(
            "Buat laporan",
            type="primary",
            icon=":material/description:",
            on_click=shortcut,
            args=(page,),
            width="stretch",
        )
    if state.get("flash"):
        st.success(state.pop("flash"))
    try:
        if page == 9:
            admin(db)
        elif page == 2:
            upload(db)
        elif page == 8:
            if not me["participant_id"]:
                st.info("Identitas akun belum dipetakan. Silakan hubungi Admin.")
            else:
                data = db.read(page)
                if data:
                    personal(data)
                else:
                    st.info("Belum ada dataset aktif.")
        else:
            reports(db, page)
    except Exception as err:
        st.error(
            "Halaman gagal dimuat. Periksa sesi, koneksi, dan konfigurasi basis data. Kode "
            + type(err).__name__
        )
