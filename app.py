import os, secrets, sqlite3
from flask import Flask, g, render_template, request, redirect, url_for, flash, session, abort

app = Flask(__name__)
app.secret_key = os.environ.get("SECRET_KEY", secrets.token_hex(16))
ADMIN_PASSWORD = os.environ.get("ADMIN_PASSWORD", "admin123")  # demo only
GROUPS = ["A+", "A-", "B+", "B-", "AB+", "AB-", "O+", "O-"]

def db():
    if "db" not in g:
        g.db = sqlite3.connect("bloodbank.db")
        g.db.row_factory = sqlite3.Row
    return g.db

@app.teardown_appcontext
def close(_):
    if "db" in g:
        g.db.close()

def init_db():
    con = sqlite3.connect("bloodbank.db")
    con.executescript("""
    CREATE TABLE IF NOT EXISTS donors(id INTEGER PRIMARY KEY, name TEXT, blood_group TEXT, city TEXT, phone TEXT);
    CREATE TABLE IF NOT EXISTS requests(id INTEGER PRIMARY KEY, patient TEXT, blood_group TEXT, units INTEGER, hospital TEXT, phone TEXT, status TEXT DEFAULT 'Pending');
    CREATE TABLE IF NOT EXISTS stock(blood_group TEXT PRIMARY KEY, units INTEGER);
    """)
    con.executemany("INSERT OR IGNORE INTO stock VALUES(?, 0)", [(x,) for x in GROUPS])
    con.commit()
    con.close()

@app.before_request
def csrf():
    session.setdefault("token", secrets.token_hex(16))
    if request.method == "POST" and request.form.get("token") != session["token"]:
        abort(400)

def form(*fields):
    data = [request.form.get(f, "").strip() for f in fields]
    ok = all(data) and request.form.get("blood_group") in GROUPS
    phone = request.form.get("phone", "")
    return data if ok and phone.isdigit() and len(phone) == 10 else None

@app.route("/")
def home():
    return render_template("home.html", stock=db().execute("SELECT * FROM stock").fetchall())

@app.route("/donate", methods=["GET", "POST"])
def donate():
    if request.method == "POST":
        data = form("name", "blood_group", "city", "phone")
        if data:
            db().execute("INSERT INTO donors(name,blood_group,city,phone) VALUES(?,?,?,?)", data)
            db().commit()
            flash("You are registered as a donor.")
            return redirect(url_for("home"))
        flash("Fill every field and use a 10-digit phone number.")
    return render_template("donate.html", groups=GROUPS)

@app.route("/search")
def search():
    group, city = request.args.get("blood_group", ""), request.args.get("city", "").strip()
    donors = db().execute(
        "SELECT name,blood_group,city FROM donors WHERE (?='' OR blood_group=?) AND city LIKE ?",
        (group, group, f"%{city}%")).fetchall()
    return render_template("search.html", donors=donors, groups=GROUPS, group=group, city=city)

@app.route("/request", methods=["GET", "POST"])
def need_blood():
    if request.method == "POST":
        data = form("patient", "blood_group", "units", "hospital", "phone")
        if data and data[2].isdigit() and 1 <= int(data[2]) <= 10:
            db().execute("INSERT INTO requests(patient,blood_group,units,hospital,phone) VALUES(?,?,?,?,?)", data)
            db().commit()
            flash("Request sent to the blood bank.")
            return redirect(url_for("home"))
        flash("Check the fields: 1 to 10 units and a 10-digit phone number.")
    return render_template("request.html", groups=GROUPS)

@app.route("/admin", methods=["GET", "POST"])
def admin():
    if request.method == "POST" and "password" in request.form:
        if request.form["password"] == ADMIN_PASSWORD:
            session["admin"] = True
        else:
            flash("Wrong password.")
        return redirect(url_for("admin"))
    if not session.get("admin"):
        return render_template("login.html")
    if request.method == "POST":
        if "stock_group" in request.form:
            units = request.form.get("units", "")
            if units.isdigit():
                db().execute("UPDATE stock SET units=? WHERE blood_group=?", (int(units), request.form["stock_group"]))
        elif "approve" in request.form:
            r = db().execute("SELECT * FROM requests WHERE id=? AND status='Pending'", (request.form["approve"],)).fetchone()
            if r:
                done = db().execute("UPDATE stock SET units=units-? WHERE blood_group=? AND units>=?",
                                    (r["units"], r["blood_group"], r["units"])).rowcount
                if done:
                    db().execute("UPDATE requests SET status='Approved' WHERE id=?", (r["id"],))
                else:
                    flash("Not enough stock for this request.")
        db().commit()
        return redirect(url_for("admin"))
    q = lambda t: db().execute(f"SELECT * FROM {t}").fetchall()
    return render_template("admin.html", stock=q("stock"), donors=q("donors"), requests=q("requests"))

init_db()
if __name__ == "__main__":
    app.run(debug=False)
