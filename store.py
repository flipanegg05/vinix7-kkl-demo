from ingest import convert, ORDER, norm

ROLES = {
    1: "Admin",
    2: "Data Analyst",
    3: "Program Manager",
    4: "Mentor",
    5: "Partisipan",
}
PAGES = [
    "",
    "Overview",
    "Pengelolaan Dataset",
    "Participant",
    "Task & Logbook",
    "Milestone & Final Project",
    "Assessment",
    "Report Generator",
    "Dashboard Pribadi",
    "Administrasi Pengguna",
]
MENU = {
    1: [9],
    2: [1, 3, 4, 5, 6, 2, 7],
    3: [1, 3, 4, 5, 6, 7],
    4: [1, 3, 4, 5, 6],
    5: [8],
}
NEED = {
    1: ["participant_profiles"],
    3: ["participant_profiles"],
    4: ["task_submissions", "logbooks"],
    5: ["participant_profiles", "milestones", "final_projects"],
    6: ["assessments", "participant_profiles"],
    8: [
        "participant_profiles",
        "task_submissions",
        "logbooks",
        "milestones",
        "final_projects",
        "assessments",
    ],
}


def prepare(data, known, divisions):
    records, counts = convert(data, known)
    lookup = {norm(d["division_name"]): d["division_id"] for d in divisions}
    ids = {
        d["division_id"]: lookup.get(norm(d["division_name"]), d["division_id"])
        for d in records["divisions"]
    }
    for rows in records.values():
        for r in rows:
            if r.get("division_id"):
                r["division_id"] = ids[r["division_id"]]
            elif "division_name" in r:
                r["division_id"] = ids[r["division_id"]]
    return records, counts


class Supa:
    demo = False
    synthetic = False

    def __init__(self, url, key, mail, password):
        from supabase import create_client

        self.api = create_client(url, key)
        auth = self.api.auth.sign_in_with_password(
            {"email": mail, "password": password}
        )
        self.id = auth.user.id
        try:
            self.me()
        except Exception:
            try:
                self.close()
            except Exception:
                pass
            raise

    def close(self):
        self.api.auth.sign_out({"scope": "local"})

    def me(self):
        if not self.api.auth.get_session():
            raise PermissionError()
        rows = (
            self.api.table("users")
            .select("*")
            .eq("user_id", self.id)
            .eq("is_active", True)
            .execute()
            .data
        )
        if (
            len(rows) != 1
            or rows[0].get("user_id") != self.id
            or rows[0].get("is_active") is not True
            or rows[0].get("role_id") not in MENU
        ):
            raise PermissionError()
        return rows[0]

    def rpc(self, func, **kw):
        return self.api.rpc("v7_" + func, kw).execute().data

    def get(self, rel):
        data = []
        while True:
            rows = self.rpc(
                "page", relation_name=rel, start_at=len(data), batch_size=3000
            )
            if not isinstance(rows, list):
                raise RuntimeError("format")
            data.extend(rows)
            if len(rows) < 3000:
                return data

    def active(self):
        rows = (
            self.api.table("dataset_imports")
            .select("import_id, is_synthetic")
            .eq("import_status", "active")
            .execute()
            .data
        )
        self.synthetic = bool(rows and rows[0].get("is_synthetic"))
        return rows[0]["import_id"] if rows else None

    def read(self, page):
        me = self.me()
        ver = self.active()
        if page not in MENU[me["role_id"]]:
            raise PermissionError()
        if not ver:
            return {}
        data = {t: self.get(t) for t in NEED[page] + ["divisions"]}
        if self.active() != ver or self.me() != me:
            raise RuntimeError("changed")
        return data

    def upload(self, records, name, progress):
        vid = self.rpc("begin", filename=name)
        try:
            total = sum(map(len, records.values()))
            done = 0
            for table in ORDER:
                items = records[table]
                for start in range(0, len(items), 1000):
                    block = items[start : start + 1000]
                    n = self.rpc(
                        "load", version_id=vid, relation_name=table, payload=block
                    )
                    if n != len(block):
                        raise RuntimeError("Batch incomplete")
                    done += n
                    progress(done / total)
            if not self.rpc("finish", version_id=vid, activate=True):
                raise RuntimeError("Activation failed")
        except Exception:
            try:
                self.rpc("finish", version_id=vid, activate=False)
            except Exception:
                pass
            raise

    def account(self, mail, rid, active, pid):
        return self.rpc(
            "account", account_email=mail, new_role=rid, enabled=active, linked_id=pid
        )

    def assign(self, mentor, student, active):
        return self.rpc("assign", mentor=mentor, student=student, enabled=active)
