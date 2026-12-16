import os, io, re, random, json
from datetime import datetime
from functools import wraps
HERE = os.path.dirname(os.path.abspath(__file__))
if os.path.exists(os.path.join(HERE, ".env")):
    for _l in open(os.path.join(HERE, ".env"), encoding="utf-8"):
        _l = _l.strip()
        if _l and not _l.startswith("#") and "=" in _l:
            _k, _v = _l.split("=", 1); os.environ.setdefault(_k.strip(), _v.strip())
from bson import ObjectId
try:
    from perf import cached, forget
except ImportError:
    try:
        import sys; sys.path.insert(0, os.path.dirname(HERE)); from perf import cached, forget
    except ImportError:   # perf.py not available: no caching, everything still works
        def cached(key, ttl, fn): return fn()
        def forget(*prefixes): pass
from flask import has_request_context, Flask, render_template, request, redirect, url_for, flash, session, abort, send_file, jsonify
from flask_login import LoginManager, UserMixin, login_user, logout_user, login_required, current_user
from werkzeug.security import generate_password_hash, check_password_hash

app = Flask(__name__); app.secret_key = os.getenv("SECRET_KEY", "change-me")
app.config["SESSION_COOKIE_NAME"] = "bs_session"   # own cookie name so it never clashes with The Bharat Group site when both run together
lm = LoginManager(app); lm.login_view = "login"
CONTACT = dict(whatsapp=os.getenv("WHATSAPP", "919999999999"), phone=os.getenv("PHONE", "+919999999999"), email=os.getenv("EMAIL", "steel@thebharatgroup.com"))

def connect():
    try:
        from pymongo import MongoClient
        c = MongoClient(os.getenv("MONGO_URI", "mongodb://localhost:27017"), serverSelectionTimeoutMS=2500); c.admin.command("ping")
        print("MongoDB connected."); return c[os.getenv("MONGO_DB", "bharatsteel")]
    except Exception as e:
        import mongomock
        print("\n!! MongoDB not reachable (%s)\n!! Running with a TEMPORARY in-memory database. Data is lost when you stop the app.\n!! Start MongoDB or set MONGO_URI in .env to keep data.\n" % type(e).__name__)
        return mongomock.MongoClient()[os.getenv("MONGO_DB", "bharatsteel")]
db = connect()

def oid(i):
    try: return ObjectId(i)
    except Exception: abort(404)
def fx(d):
    if d:
        d["id"] = str(d["_id"])
        im = d.get("image")
        if isinstance(im, str) and im.startswith("/static/"): d["image"] = (request.script_root if has_request_context() else "") + im   # works when mounted under /steel
    return d
def many(col, q=None, sort=None, limit=0):
    cur = db[col].find(q or {})
    if sort: cur = cur.sort(*sort)
    if limit: cur = cur.limit(limit)
    return [fx(d) for d in cur]
def one(col, i): return fx(db[col].find_one({"_id": oid(i)}) or abort(404))
def slug(s): return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")

class User(UserMixin):
    def __init__(s, d): s.id = str(d["_id"]); s.name = d["name"]; s.role = d["role"]; s.vendor = d.get("vendor")
@lm.user_loader
def load(i):
    try: d = db.users.find_one({"_id": ObjectId(i)})
    except Exception: return None
    return User(d) if d else None
def role_required(*roles):
    def d(f):
        @wraps(f)
        @login_required
        def w(*a, **k):
            if current_user.role not in roles: abort(403)
            return f(*a, **k)
        return w
    return d
def _rating_stats():
    def load():
        r = next(iter(db.ratings.aggregate([{"$match": {"rating": {"$in": [1, 2, 3, 4, 5]}}}, {"$group": {"_id": None, "n": {"$sum": 1}, "avg": {"$avg": "$rating"}}}])), None)
        return dict(count=r["n"], avg=round(r["avg"], 1)) if r and r["avg"] is not None else dict(count=0, avg=0)
    return cached("rating", 20, load)   # was: 2 database queries on EVERY page view
def visitors_count(): return _rating_stats()["count"]
def rating_summary(): return _rating_stats()
@app.context_processor
def ctx(): return dict(cart_count=cart_count(), B=request.script_root, group_home="/" if request.script_root else None, year=datetime.now().year, C=CONTACT, cats=cached("cats", 60, lambda: many("categories")), active_clients=visitors_count(), RS=rating_summary())

@app.route("/")
def index():
    featured, latest = cached("home", 30, lambda: (many("products", limit=4), many("products", sort=("_id", -1), limit=4)))
    return render_template("index.html", featured=featured, latest=latest)
DID_RE = re.compile(r"^[A-Za-z0-9-]{16,64}$")
@app.route("/api/rate", methods=["POST"])
def api_rate():
    """Store a welcome-screen rating. Each device counts once: a device is recognised by a long-lived cookie
    and by the id kept in the browser's localStorage, so repeat ratings from the same device never raise the total."""
    d = request.get_json(silent=True) or {}
    try: rating = int(d.get("rating")); assert 1 <= rating <= 5
    except Exception: return {"error": "invalid rating"}, 400
    ids = [x for x in {request.cookies.get("bs_did"), d.get("device_id")} if x and DID_RE.match(str(x))]
    if not ids: return {"error": "invalid device"}, 400
    ex = db.ratings.find_one({"ids": {"$in": ids}})
    if ex: db.ratings.update_one({"_id": ex["_id"]}, {"$addToSet": {"ids": {"$each": ids}}}); new = False
    else: db.ratings.insert_one(dict(ids=ids, rating=rating, created=datetime.utcnow().strftime("%d %b %Y %H:%M"))); new = True
    forget("rating"); rs = rating_summary()
    r = app.response_class(json.dumps(dict(counted=new, active_clients=rs["count"], rating_avg=rs["avg"], rating_count=rs["count"])), mimetype="application/json")
    r.set_cookie("bs_did", ids[0], max_age=60*60*24*365*5, samesite="Lax", httponly=True)
    return r
@app.route("/api/rating-summary")
def api_rating_summary():
    s = rating_summary()
    return app.response_class(json.dumps(dict(active_clients=visitors_count(), rating_avg=s["avg"], rating_count=s["count"])), mimetype="application/json", headers={"Cache-Control": "no-store"})
@app.errorhandler(403)
@app.errorhandler(404)
def err_page(e):
    code = getattr(e, "code", 404)
    return render_template("error.html", code=code, msg="You do not have access to this page." if code == 403 else "We could not find that page."), code
@app.route("/favicon.ico")
def favicon(): return send_file(os.path.join(app.static_folder, "favicon.ico"), mimetype="image/x-icon")
@app.route("/connect")
def connect_page(): return render_template("connect.html")
@app.route("/products")
def products():
    s = request.args; q = {}
    if s.get("q"): q["$or"] = [{"name": {"$regex": re.escape(s["q"]), "$options": "i"}}, {"grade": {"$regex": re.escape(s["q"]), "$options": "i"}}]
    if s.get("cat"): q["cat"] = s["cat"]
    if s.get("grade"): q["grade"] = {"$regex": re.escape(s["grade"]), "$options": "i"}
    q["image"] = {"$nin": ["", None]}  # hide "photo coming soon" cards from the listing until a real photo is added
    return render_template("products.html", items=many("products", q, ("name", -1 if s.get("sort") == "name_desc" else 1)))
@app.route("/product/<i>")
def product(i): return render_template("product.html", p=one("products", i))
@app.route("/compare")
def compare(): return render_template("compare.html", items=many("products", {"_id": {"$in": [oid(x) for x in request.args.getlist("id")]}}))
@app.route("/enquiry/<i>", methods=["POST"])
def enquiry(i):
    f = request.form; p = one("products", i)
    try: qty = float(f["qty"]); assert qty > 0
    except Exception: flash("Enter a valid quantity.", "err"); return redirect(url_for("product", i=i))
    db.enquiries.insert_one(dict(user=current_user.id if current_user.is_authenticated else None, product=p["name"], name=f.get("name", ""), phone=f.get("phone", ""),
        qty=qty, grade=f.get("grade"), location=f.get("location"), notes=f.get("notes"), status="New", created=datetime.utcnow().strftime("%d %b %Y %H:%M")))
    flash("Enquiry sent. We will send you a quotation shortly.", "ok"); return redirect(url_for("product", i=i))

def send_otp(uid):
    code = f"{random.randint(0, 999999):06d}"; session["otp"] = (str(uid), code); print(f"\n[OTP] verification code: {code}\n")
    # Real email: set SMTP_HOST, SMTP_PORT, SMTP_USER, SMTP_PASSWORD (and optionally SMTP_FROM) in .env / Render. Without them the code only prints in the server log.
    host = os.getenv("SMTP_HOST"); u = db.users.find_one({"_id": ObjectId(str(uid))})
    if host and u:
        try:
            import smtplib
            from email.message import EmailMessage
            m = EmailMessage(); m["Subject"] = "Your Bharat Steel verification code"; m["From"] = os.getenv("SMTP_FROM") or os.getenv("SMTP_USER") or CONTACT["email"]; m["To"] = u["email"]
            m.set_content(f"Your Bharat Steel verification code is {code}. It is for your account only. If you did not ask for it, ignore this email.")
            with smtplib.SMTP(host, int(os.getenv("SMTP_PORT", "587")), timeout=15) as sm:
                sm.starttls()
                if os.getenv("SMTP_USER"): sm.login(os.getenv("SMTP_USER"), os.getenv("SMTP_PASSWORD", ""))
                sm.send_message(m)
        except Exception as e: print("[OTP] email failed:", type(e).__name__, e)
@app.route("/register", methods=["GET", "POST"])
def register():
    if request.method == "POST":
        f = request.form; em = f["email"].lower()
        if len(f["pw"]) < 8: flash("Password needs at least 8 characters.", "err")
        elif db.users.find_one({"email": em}): flash("Email already registered. Log in instead.", "err")
        else:
            r = db.users.insert_one(dict(name=f["name"], email=em, phone=f["phone"], pw=generate_password_hash(f["pw"]), role="customer", verified=False))
            send_otp(r.inserted_id); return redirect(url_for("verify"))
    return render_template("auth.html", mode="register")
@app.route("/verify", methods=["GET", "POST"])
def verify():
    if request.method == "POST" and session.get("otp"):
        uid, code = session["otp"]
        if request.form["otp"] == code:
            db.users.update_one({"_id": ObjectId(uid)}, {"$set": {"verified": True}}); session.pop("otp"); login_user(load(uid)); return redirect(url_for("dashboard"))
        flash("Wrong code. Check and try again.", "err")
    return render_template("auth.html", mode="verify")
@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        u = db.users.find_one({"email": request.form["email"].lower()})
        if u and check_password_hash(u["pw"], request.form["pw"]):
            if not u.get("verified"): send_otp(u["_id"]); return redirect(url_for("verify"))
            login_user(User(u)); return redirect(url_for("dashboard"))
        flash("Email or password is incorrect.", "err")
    return render_template("auth.html", mode="login")
@app.route("/logout")
def logout(): logout_user(); return redirect(url_for("index"))

@app.route("/dashboard")
@login_required
def dashboard():
    u = current_user
    if u.role == "admin": return redirect(url_for("admin"))
    if u.role == "vendor": return render_template("dash.html", purchases=many("purchases", {"vendor": u.vendor}), orders=[], enq=[], wish=[])
    return render_template("dash.html", purchases=None, orders=many("orders", {"user": u.id}, ("_id", -1)), enq=many("enquiries", {"user": u.id}), wish=many("wishlist", {"user": u.id}))
@app.route("/wishlist/<i>")
@login_required
def wishlist(i):
    p = one("products", i)
    if not db.wishlist.find_one({"user": current_user.id, "pid": i}): db.wishlist.insert_one(dict(user=current_user.id, pid=i, name=p["name"]))
    flash("Saved to wishlist.", "ok"); return redirect(request.referrer or url_for("products"))
# ---------- Cart: works for everyone, no login needed (kept in the visitor's session) ----------
MAX_LINES, MAX_QTY = 50, 100000
def cart_data(): return session.get("cart") or {}
def cart_count(): return len(cart_data())
def wants_json(): return request.headers.get("X-Requested-With") == "fetch" or request.accept_mimetypes.best == "application/json"
def parse_qty(v):
    try: q = round(float(v), 2)
    except Exception: return None
    return q if 0 < q <= MAX_QTY else None
def cart_reply(msg, ok=True, status=200, **extra):
    if wants_json(): return jsonify(ok=ok, msg=msg, count=cart_count(), **extra), status
    flash(msg, "ok" if ok else "err"); return redirect(request.referrer or url_for("cart"))
def cart_items():
    c = cart_data(); ids = []
    for k in c:
        try: ids.append(ObjectId(k))
        except Exception: pass
    found = {p["id"]: p for p in many("products", {"_id": {"$in": ids}})} if ids else {}
    return [dict(pid=k, name=found[k]["name"], unit=found[k].get("unit", "MT"), grade=found[k].get("grade", ""), image=found[k].get("image", ""), qty=q) for k, q in c.items() if k in found]

@app.route("/cart", methods=["GET", "POST"])
def cart():
    if request.method == "POST":
        qty = parse_qty(request.form.get("qty", 1))
        if qty is None: return cart_reply("Enter a valid quantity.", False, 400)
        p = one("products", request.form.get("pid", ""))
        c = dict(cart_data())
        if p["id"] not in c and len(c) >= MAX_LINES: return cart_reply("Your cart is full. Please place this order first.", False, 400)
        c[p["id"]] = min(round(c.get(p["id"], 0) + qty, 2), MAX_QTY)   # adding the same product again increases its quantity
        session["cart"] = c; session.modified = True
        return cart_reply("%s added to cart." % p["name"], True, 200, name=p["name"])
    return render_template("cart.html", items=cart_items())
@app.route("/cart/update", methods=["POST"])
def cart_update():
    c = dict(cart_data()); pid = request.form.get("pid", ""); qty = parse_qty(request.form.get("qty"))
    if pid not in c: return cart_reply("Item not in your cart.", False, 404)
    if qty is None: return cart_reply("Enter a valid quantity.", False, 400)
    c[pid] = qty; session["cart"] = c; session.modified = True
    return cart_reply("Quantity updated.")
@app.route("/cart/remove", methods=["POST"])
def cart_remove():
    c = dict(cart_data()); c.pop(request.form.get("pid", ""), None); session["cart"] = c; session.modified = True
    return cart_reply("Item removed.")
@app.route("/cart/clear", methods=["POST"])
def cart_clear():
    session.pop("cart", None); return cart_reply("Cart cleared.")
@app.route("/checkout", methods=["POST"])
def checkout():
    items = cart_items(); f = request.form
    if not items: flash("Your cart is empty.", "err"); return redirect(url_for("cart"))
    name, phone, loc = f.get("name", "").strip(), f.get("phone", "").strip(), f.get("location", "").strip()
    email = f.get("email", "").strip()
    if not name or not loc or len(re.sub(r"\D", "", phone)) < 10:
        flash("Please enter your name, a valid phone number and delivery location.", "err"); return redirect(url_for("cart"))
    r = db.orders.insert_one(dict(user=current_user.id if current_user.is_authenticated else None, customer=name[:120], phone=phone[:30], email=email[:150],
        location=loc[:200], notes=f.get("notes", "").strip()[:500], status="Pending", created=datetime.utcnow().strftime("%d %b %Y"),
        items=[dict(name=c["name"], qty=c["qty"], unit=c["unit"]) for c in items]))
    session.pop("cart", None); session["last_order"] = str(r.inserted_id)
    return redirect(url_for("order_placed", i=str(r.inserted_id)))
@app.route("/order/<i>/placed")
def order_placed(i):
    o = one("orders", i)
    if session.get("last_order") != i and not (current_user.is_authenticated and (current_user.role == "admin" or o.get("user") == current_user.id)): abort(404)
    return render_template("order_placed.html", o=o)
@app.route("/slip/<i>")
def slip(i):
    from reportlab.lib.pagesizes import A4
    from reportlab.pdfgen import canvas
    o = one("orders", i)
    if not (session.get("last_order") == i or (current_user.is_authenticated and (current_user.role == "admin" or o.get("user") == current_user.id))): abort(403)
    b = io.BytesIO(); c = canvas.Canvas(b, pagesize=A4)
    c.drawImage(os.path.join(app.static_folder, "logo.png"), 40, 760, 150, 70, preserveAspectRatio=True, mask="auto")
    c.setFont("Helvetica-Bold", 16); c.drawString(40, 735, f"ORDER SLIP #{o['id'][-6:].upper()}"); c.setFont("Helvetica", 10)
    c.drawString(40, 718, f"Customer: {o['customer']} | {o['created']} | Status: {o['status']}"); y = 700
    if o.get("phone"): c.drawString(40, y, f"Phone: {o['phone']}   Delivery: {o.get('location', '')}"); y -= 18
    y -= 8
    for it in o["items"]: c.drawString(40, y, it["name"]); c.drawRightString(555, y, f"{it['qty']:g} {it['unit']}"); y -= 18
    c.save(); b.seek(0); return send_file(b, mimetype="application/pdf", download_name="order-slip.pdf")

@app.route("/wa-qr.svg")
def wa_qr():
    import segno
    u = request.args.get("u", "")
    if not u.startswith("https://wa.me/") or len(u) > 1200: abort(400)
    b = io.BytesIO(); segno.make(u, error="m").save(b, kind="svg", scale=8, border=1, dark="#0B2447")
    return app.response_class(b.getvalue(), mimetype="image/svg+xml", headers={"Cache-Control": "public, max-age=86400"})

COLS = {"products": ["name", "category", "grade", "size", "thickness", "weight", "stock", "unit"], "vendors": ["name", "gst", "phone", "email", "address"],
    "purchases": ["vendor", "item", "qty", "created"], "orders": ["customer", "created", "status"], "enquiries": ["name", "phone", "product", "qty", "location", "status"],
    "customers": ["name", "email", "phone", "verified"]}
FIELDS = {"products": COLS["products"] + ["image"], "vendors": COLS["vendors"], "purchases": ["vendor", "item", "qty"]}
def col(k): return "users" if k == "customers" else k
@app.route("/admin")
@role_required("admin")
def admin():
    st = {"Products": db.products.count_documents({}), "Customers": db.users.count_documents({"role": "customer"}), "Orders": db.orders.count_documents({}),
        "New enquiries": db.enquiries.count_documents({"status": "New"}), "Vendors": db.vendors.count_documents({}), "Website visitors": visitors_count()}
    return render_template("admin.html", st=st, kinds=COLS.keys())
@app.route("/admin/<kind>", methods=["GET", "POST"])
@role_required("admin")
def admin_list(kind):
    if kind not in COLS: abort(404)
    if request.method == "POST": forget()
    if request.method == "POST" and kind in FIELDS:
        d = {f: request.form.get(f, "").strip() for f in FIELDS[kind]}
        for f in ("stock", "qty"):
            if f in d:
                try: d[f] = float(d[f] or 0)
                except ValueError: flash("Quantity and stock must be numbers.", "err"); return redirect(request.url)
        if kind == "products": d["cat"] = slug(d["category"])
        if kind == "purchases": d["created"] = datetime.utcnow().strftime("%d %b %Y")
        db[kind].insert_one(d)
        if kind == "products" and not db.categories.find_one({"slug": d["cat"]}): db.categories.insert_one(dict(name=d["category"], slug=d["cat"]))
        flash("Saved.", "ok"); return redirect(request.url)
    return render_template("admin_list.html", kind=kind, cols=COLS[kind], rows=many(col(kind), {"role": "customer"} if kind == "customers" else None, ("_id", -1)), fields=FIELDS.get(kind))
@app.route("/admin/<kind>/<i>/status", methods=["POST"])
@role_required("admin")
def admin_status(kind, i):
    if kind in ("orders", "enquiries"): db[kind].update_one({"_id": oid(i)}, {"$set": {"status": request.form["status"]}})
    return redirect(url_for("admin_list", kind=kind))

# (name, category, photo slug in static/products/real/ or None, grade, size, thickness, weight, unit)
# One catalog entry per name plate in the product photos. Entries with photo None show a neutral "photo coming soon" tile.
CATALOG = [
    ("MS ERW Pipes", "Steel Pipes", "ms-erw-pipes", "IS 1239 / IS 3589", '1/2"-8"', "2-8 mm", "1.2-28 kg/m", "MT"),
    ("GI Pipes Class A (Light) - Yellow Band", "Steel Pipes", "gi-pipes-class-a", "IS 1239 Part 1 - Light", '1/2"-6"', "2-6 mm", "1.2-20 kg/m", "MT"),
    ("GI Pipes Class B (Medium) - Blue Band", "Steel Pipes", "gi-pipes-class-b", "IS 1239 Part 1 - Medium", '1/2"-6"', "2-6 mm", "1.2-20 kg/m", "MT"),
    ("GI Pipes Class C (Heavy) - Red Band", "Steel Pipes", "gi-pipes-class-c", "IS 1239 Part 1 - Heavy", '1/2"-6"', "2-6 mm", "1.2-20 kg/m", "MT"),
    ("GP Pipes", "Steel Pipes", None, "IS 4736", '1/2"-6"', "1.6-5 mm", "1-16 kg/m", "MT"),
    ("Seamless Pipes", "Steel Pipes", None, "IS 1978 / API 5L", '1/2"-24"', "3-40 mm", "1.5-250 kg/m", "MT"),
    ("Spiral Welded Pipes", "Steel Pipes", None, "IS 3589", "200-3000 mm", "4-20 mm", "20-800 kg/m", "MT"),
    ("Fire Fighting Pipes", "Steel Pipes", None, "IS 3589 / IS 1239 Sch 40", '1/2"-12"', "2.5-10 mm", "1.2-60 kg/m", "MT"),

    ("Elbows", "Fire Fighting Fittings", None, "UL/FM Ductile Iron", '1"-12"', "-", "0.4-15 kg", "PCS"),
    ("Tees", "Fire Fighting Fittings", None, "UL/FM Ductile Iron", '1"-12"', "-", "0.5-18 kg", "PCS"),
    ("Couplings", "Fire Fighting Fittings", None, "UL/FM Ductile Iron", '1"-12"', "-", "0.3-10 kg", "PCS"),
    ("Flanges", "Fire Fighting Fittings", None, "UL/FM Ductile Iron", '1"-12"', "-", "0.5-12 kg", "PCS"),
    ("Reducers", "Fire Fighting Fittings", None, "UL/FM Ductile Iron", '1"-12"', "-", "0.4-14 kg", "PCS"),
    ("Other relevant fittings", "Fire Fighting Fittings", None, "UL/FM Ductile Iron", '1"-12"', "-", "0.3-15 kg", "PCS"),

    ("Round", "Hollow Sections", None, "IS 4923", "15-508 mm OD", "2-12 mm", "0.6-120 kg/m", "MT"),
    ("MS Square Hollow Section (SHS)", "Hollow Sections", "ms-shs", "IS 4923", "20x20-300x300 mm", "2-12 mm", "1.1-100 kg/m", "MT"),
    ("GI Square Hollow Section (Galvanized)", "Hollow Sections", "gi-shs", "IS 4923", "20x20-300x300 mm", "2-12 mm", "1.1-100 kg/m", "MT"),
    ("Heavy Gauge SHS (Thick Wall)", "Hollow Sections", "heavy-gauge-shs", "IS 4923", "20x20-300x300 mm", "2-12 mm", "1.1-100 kg/m", "MT"),
    ("Light Gauge SHS (Thin Wall)", "Hollow Sections", "light-gauge-shs", "IS 4923", "20x20-300x300 mm", "2-12 mm", "1.1-100 kg/m", "MT"),
    ("MS Rectangular Hollow Section (RHS)", "Hollow Sections", "ms-rhs", "IS 4923", "40x20-400x200 mm", "2-12 mm", "1.3-110 kg/m", "MT"),
    ("GI Rectangular Hollow Section (Galvanized)", "Hollow Sections", "gi-rhs", "IS 4923", "40x20-400x200 mm", "2-12 mm", "1.3-110 kg/m", "MT"),
    ("Heavy Gauge RHS (Thick Wall)", "Hollow Sections", "heavy-gauge-rhs", "IS 4923", "40x20-400x200 mm", "2-12 mm", "1.3-110 kg/m", "MT"),
    ("Light Gauge RHS (Thin Wall)", "Hollow Sections", "light-gauge-rhs", "IS 4923", "40x20-400x200 mm", "2-12 mm", "1.3-110 kg/m", "MT"),

    ("Equal Angle (Equal Leg)", "Structural Steel", "equal-angle", "IS 2062", "25x25-100x100 mm", "3-10 mm", "1.1-14.9 kg/m", "MT"),
    ("Unequal Angle (Unequal Leg)", "Structural Steel", "unequal-angle", "IS 2062", "25x25-100x100 mm", "3-10 mm", "1.1-14.9 kg/m", "MT"),
    ("Slotted Angle (Perforated)", "Structural Steel", "slotted-angle", "IS 2062", "25x25-100x100 mm", "3-10 mm", "1.1-14.9 kg/m", "MT"),
    ("Galvanized Angle (GI Angle)", "Structural Steel", "galvanized-angle", "IS 2062", "25x25-100x100 mm", "3-10 mm", "1.1-14.9 kg/m", "MT"),
    ("MS Channel (ISMC / U-Channel)", "Structural Steel", "ms-channel", "IS 2062", "75-300 mm", "-", "7.1-46 kg/m", "MT"),
    ("C-Channel (Lipped Purlin)", "Structural Steel", "c-channel", "IS 2062", "75-300 mm", "-", "7.1-46 kg/m", "MT"),
    ("Slotted Channel (Strut)", "Structural Steel", "slotted-channel", "IS 2062", "75-300 mm", "-", "7.1-46 kg/m", "MT"),
    ("GI Channel (Galvanized)", "Structural Steel", "gi-channel", "IS 2062", "75-300 mm", "-", "7.1-46 kg/m", "MT"),
    ("I-Beam (ISMB / Standard)", "Structural Steel", "i-beam", "IS 2062", "100-600 mm", "-", "11.5-122 kg/m", "MT"),
    ("H-Beam (Wide Flange)", "Structural Steel", "h-beam", "IS 2062", "100-600 mm", "-", "11.5-122 kg/m", "MT"),
    ("Universal Beam (UB / UC)", "Structural Steel", "universal-beam", "IS 2062", "100-600 mm", "-", "11.5-122 kg/m", "MT"),
    ("RSJ Beam (Rolled Steel Joist)", "Structural Steel", "rsj-beam", "IS 2062", "100-600 mm", "-", "11.5-122 kg/m", "MT"),
    ("MS Flat (Hot Rolled)", "Structural Steel", "ms-flat", "IS 2062", "20x5-200x25 mm", "5-25 mm", "0.8-39 kg/m", "MT"),
    ("GI Flat (Galvanized / Earthing)", "Structural Steel", "gi-flat", "IS 2062", "20x5-200x25 mm", "5-25 mm", "0.8-39 kg/m", "MT"),
    ("Bright Flat (Cold Drawn)", "Structural Steel", "bright-flat", "IS 2062", "20x5-200x25 mm", "5-25 mm", "0.8-39 kg/m", "MT"),
    ("Slotted Flat (Perforated)", "Structural Steel", "slotted-flat", "IS 2062", "20x5-200x25 mm", "5-25 mm", "0.8-39 kg/m", "MT"),
    ("MS Plate (Hot Rolled)", "Structural Steel", "ms-plate", "IS 2062 E350", "1500x6000 mm", "10-100 mm", "-", "MT"),
    ("Chequered Plate (Anti-Slip)", "Structural Steel", "chequered-plate", "IS 2062 E350", "1500x6000 mm", "10-100 mm", "-", "MT"),
    ("GI Plate (Galvanized)", "Structural Steel", "gi-plate", "IS 2062 E350", "1500x6000 mm", "10-100 mm", "-", "MT"),
    ("CR Plate (Cold Rolled)", "Structural Steel", "cr-plate", "IS 2062 E350", "1500x6000 mm", "10-100 mm", "-", "MT"),
    ("Sheets", "Structural Steel", None, "IS 2062 E250", "1250x2500 mm", "2-12 mm", "-", "MT"),
    ("Other structural products", "Structural Steel", None, "IS 2062", "As per drawing", "-", "-", "MT"),

    ("Fe 500 TMT Bar (Standard)", "TMT Bars", "tmt-fe-500", "IS 1786 Fe 500", "8-32 mm", "-", "0.395-6.31 kg/m", "MT"),
    ("Fe 500D TMT Bar (High Ductility)", "TMT Bars", "tmt-fe-500d", "IS 1786 Fe 500D", "8-32 mm", "-", "0.395-6.31 kg/m", "MT"),
    ("Fe 550D TMT Bar (High Strength)", "TMT Bars", "tmt-fe-550d", "IS 1786 Fe 550D", "8-32 mm", "-", "0.395-6.31 kg/m", "MT"),
    ("CRS TMT Bar (Corrosion Resistant)", "TMT Bars", "tmt-crs", "IS 1786 Fe 500 CRS", "8-32 mm", "-", "0.395-6.31 kg/m", "MT"),
]
# earlier generic entries that are now split per name plate (removed only if still the untouched seeded copy)
REPLACED = ["GI Pipes", "Beams", "Channels", "Angles", "Flats", "Plates", "Square", "Rectangular"]
def img_path(slug_): return ("/static/products/real/%s.jpg" % slug_) if slug_ else ""
def is_seed_img(im): return not im or im.startswith("/static/products/photos/") or im.startswith("/static/products/real/")

def seed():
    by_name = {d["name"]: d for d in db.products.find({}, {"name": 1, "image": 1})}   # one read, not one per product
    for n in REPLACED:
        d = by_name.get(n)
        if d and is_seed_img(d.get("image", "")): db.products.delete_one({"_id": d["_id"]}); by_name.pop(n, None)
    have_cats = {c["slug"] for c in db.categories.find({}, {"slug": 1})}
    for n, cat, img, g, s, t, w, u in CATALOG:
        if slug(cat) not in have_cats: db.categories.insert_one(dict(name=cat, slug=slug(cat))); have_cats.add(slug(cat))
        d = by_name.get(n)
        if d:
            if is_seed_img(d.get("image", "")) and d.get("image", "") != img_path(img): db.products.update_one({"_id": d["_id"]}, {"$set": {"image": img_path(img)}})
            continue
        db.products.insert_one(dict(name=n, category=cat, cat=slug(cat), image=img_path(img), grade=g, size=s, thickness=t, weight=w, stock=100.0, unit=u))
    if not db.users.count_documents({}):
        db.users.insert_one(dict(name="Admin", email=(os.getenv("STEEL_ADMIN_EMAIL") or os.getenv("ADMIN_EMAIL") or "steel@thebharatgroup.com").lower(), pw=generate_password_hash(os.getenv("STEEL_ADMIN_PASSWORD") or os.getenv("ADMIN_PASSWORD") or "admin12345"), role="admin", verified=True))
seed()
if __name__ == "__main__":
    import socket
    port = int(os.getenv("PORT", "5000"))
    try:
        _s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM); _s.connect(("8.8.8.8", 80)); ip = _s.getsockname()[0]; _s.close()
    except Exception: ip = "127.0.0.1"
    print(f"\n>>> This computer : http://127.0.0.1:{port}\n>>> Phone / other devices on same Wi-Fi : http://{ip}:{port}\n>>> (Ctrl+C to stop)\n")
    app.run(host="0.0.0.0", port=port, debug=False)
