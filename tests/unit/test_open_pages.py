"""CODE-SEC-012: an address that returns data about people, and no login check seen on its way. It asks a person, it never
fails and never passes. More than 50 look-alikes that must not be called open. Made-up code only."""

import pytest

from dpdp_guard.report import run_scan

RULE = "CODE-SEC-012"
JS = "const express=require('express');const app=express();\n"
GUARDED = "app.get('/me',requireLogin,async(req,res)=>{const u=await User.findById(req.user.id);res.json({name:u.name,email:u.email})});\n"
LIST = "async(req,res)=>{const o=await Order.find();res.json(o.map(x=>({name:x.name,email:x.email,phone:x.phone})))}"
OPEN_ADMIN = f"app.get('/admin/orders',{LIST});\n"
FLASK = "from flask import Flask, jsonify\napp = Flask(__name__)\n\n\n"
FLASK_ME = "@app.get('/me')\n@login_required\ndef me():\n    u = User.query.get(current_user.id)\n    return jsonify(email=u.email)\n\n\n"
PY_LIST = "    rows = Customer.query.all()\n    return jsonify([{'name': r.name, 'email': r.email, 'phone': r.phone} for r in rows])\n"
FAST = "from fastapi import FastAPI, Depends\napp = FastAPI()\n\n\n"
FAST_LIST = "    rows = db.query(Customer).all()\n    return [{'email': r.email, 'phone': r.phone} for r in rows]\n"
JAVA = "import org.springframework.web.bind.annotation.*;\n%s@RestController\npublic class A {\n%s\n}\n"
JAVA_LIST = '  %s@GetMapping("/admin/customers")\n  public List<Customer> all(%s) { List<Customer> c = customerRepository.findAll(); return c; }'
CS = '%s[ApiController]\npublic class AdminController : ControllerBase {\n  %s[HttpGet("/admin/customers")]\n  public IActionResult All() { var c = _db.Customers.ToList(); return Ok(c.Select(x => new { x.Email, x.Phone })); }\n}\n'


def scan(tmp_path, files):
    for name, text in files.items():
        f = tmp_path / name
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(text, encoding="utf-8")
    return run_scan(repo_url=str(tmp_path), allow_local=True)


OPEN = {
    "the function stands in another file": {
        "routes/admin.js": JS
        + GUARDED
        + "const c=require('../c');\nconst router=express.Router();\nrouter.get('/admin/orders',c.listOrders);\n",
        "c.js": "exports.listOrders=async function listOrders(req,res){const o=await Order.find();res.json(o.map(x=>({email:x.email,phone:x.phone})))};\n",
    },
    "another file, inside a helper": {
        "routes/admin.js": JS + GUARDED + "router.route('/admin/orders').get(catchAsync(c.listOrders));\n",
        "c.js": "const listOrders=async(req,res)=>{const o=await Order.find();res.json(o.map(x=>({email:x.email})))};\nmodule.exports={listOrders};\n",
    },
    "the pilot test: admin/orders": {"a.js": JS + GUARDED + OPEN_ADMIN},
    "admin, and no login in the project at all": {"a.js": JS + OPEN_ADMIN},
    "not admin, but others ask for a login": {"a.js": JS + GUARDED + f"app.get('/orders',{LIST});\n"},
    "a named handler": {"a.js": JS + GUARDED + f"const list={LIST};\napp.get('/admin/orders',list);\n"},
    "only a harmless step before it": {"a.js": JS + GUARDED + f"app.get('/admin/orders',rateLimiter,{LIST});\n"},
    "a router": {"a.js": JS + GUARDED + f"const router=express.Router();router.get('/export/customers',{LIST});\n"},
    "sessions are on, but nobody asks": {
        "a.js": JS + "app.use(session({secret:s}));app.use(passport.initialize());\n" + GUARDED + OPEN_ADMIN
    },
    "typescript": {"a.ts": JS + GUARDED + OPEN_ADMIN},
    "flask": {"a.py": FLASK + FLASK_ME + "@app.get('/admin/customers')\ndef customers():\n" + PY_LIST},
    "fastapi": {"a.py": FAST + "@app.get('/admin/customers')\ndef customers():\n" + FAST_LIST},
    "spring": {"A.java": JAVA % ("", JAVA_LIST % ("", ""))},
    "asp.net": {"A.cs": CS % ("", "")},
}
CLOSED = {
    "login before a function in another file": {
        "r.js": JS + "router.route('/admin/orders').get(auth('getOrders'),validate(x),c.listOrders);\n",
        "c.js": "exports.listOrders=async function listOrders(req,res){const o=await Order.find();res.json(o.map(x=>x.email))};\n",
    },
    "two functions with that name": {
        "r.js": JS + GUARDED + "router.get('/admin/orders',c.list);\n",
        "c.js": "exports.list=async function list(req,res){const o=await Order.find();res.json(o.map(x=>x.email))};\n",
        "d.js": "exports.list=async function list(req,res){const o=await Colour.find();res.json(o)};\n",
    },
    "login before it": {"a.js": JS + GUARDED + f"app.get('/admin/orders',requireLogin,{LIST});\n"},
    "a list of guards": {"a.js": JS + f"app.get('/admin/orders',[authenticate,isAdmin],{LIST});\n"},
    "a guard that is called": {"a.js": JS + f"app.get('/admin/orders',requireRole('admin'),{LIST});\n"},
    "passport": {"a.js": JS + f"app.get('/admin/orders',passport.authenticate('jwt'),{LIST});\n"},
    "a member of an object": {"a.js": JS + f"app.get('/admin/orders',mw.checkToken,{LIST});\n"},
    "a function around the handler": {"a.js": JS + f"app.get('/admin/orders',withAuth({LIST}));\n"},
    "an unknown step before it": {"a.js": JS + GUARDED + f"app.get('/admin/orders',step,{LIST});\n"},
    "app.use before it": {"a.js": JS + "app.use(requireAuth);\n" + GUARDED + OPEN_ADMIN},
    "app.use for a part": {"a.js": JS + "app.use('/admin',ensureAdmin);\n" + GUARDED + OPEN_ADMIN},
    "router.use": {
        "a.js": JS
        + "const router=express.Router();router.use(verifyToken);\n"
        + f"router.get('/admin/orders',{LIST});\n"
    },
    "use with a call": {"a.js": JS + "app.use(jwt({secret:k}));\n" + OPEN_ADMIN},
    "app.use in another file": {
        "main.js": JS + "app.use('/api',authMiddleware,require('./r'));\n",
        "r.js": OPEN_ADMIN.replace("app.", "router."),
    },
    "a hook of fastify": {"a.js": "fastify.addHook('onRequest',check);\n" + f"fastify.get('/admin/orders',{LIST});\n"},
    "looks at the session": {
        "a.js": JS
        + GUARDED
        + "app.get('/admin/orders',async(req,res)=>{if(!req.session.user)return res.status(401).end();const o=await Order.find();res.json(o.map(x=>x.email))});\n"
    },
    "looks at the header": {
        "a.js": JS
        + GUARDED
        + "app.get('/admin/orders',async(req,res)=>{check(req.headers.authorization);const o=await Order.find();res.json(o.map(x=>x.email))});\n"
    },
    "reads the token": {
        "a.js": JS
        + GUARDED
        + "app.get('/admin/orders',async(req,res)=>{const t=jwt.verify(req.query.t,K);const o=await Order.find();res.json(o.map(x=>x.email))});\n"
    },
    "nest guard": {
        "a.ts": "@Controller('admin')\n@UseGuards(JwtGuard)\nexport class A {\n  @Get('orders')\n  async all() { const o = await this.orders.find(); return o.map(x => x.email); }\n}\n"
    },
    "next middleware": {
        "middleware.ts": "export function middleware(req){const s=req.cookies.get('session');if(!s)return NextResponse.redirect('/login')}\n",
        "a.js": JS + OPEN_ADMIN,
    },
    "no data about people": {
        "a.js": JS
        + GUARDED
        + "app.get('/admin/settings',async(req,res)=>{const s=await Setting.find();res.json(s.map(x=>x.colour))});\n"
    },
    "sends no answer with data": {"a.js": JS + GUARDED + "app.get('/admin/ping',(req,res)=>{res.end('ok')});\n"},
    "saves, does not read": {
        "a.js": JS
        + GUARDED
        + "app.post('/admin/orders',async(req,res)=>{await Order.create({email:req.body.email});res.end()});\n"
    },
    "the login itself": {
        "a.js": JS
        + GUARDED
        + "app.get('/login',async(req,res)=>{const u=await User.findOne({email:req.query.email});res.json({name:u.name})});\n"
    },
    "forgotten password": {
        "a.js": JS
        + GUARDED
        + "app.get('/forgot-password',async(req,res)=>{const u=await User.findOne({email:req.query.email});res.json({name:u.name})});\n"
    },
    "a webhook": {"a.js": JS + GUARDED + f"app.get('/webhooks/orders',{LIST});\n"},
    "products": {
        "a.js": JS
        + GUARDED
        + "app.get('/products',async(req,res)=>{const p=await Product.find();res.json(p.map(x=>({name:x.name})))});\n"
    },
    "the team page": {"a.js": JS + GUARDED + f"app.get('/team',{LIST});\n"},
    "doctors of a clinic": {"a.js": JS + GUARDED + f"app.get('/doctors',{LIST});\n"},
    "a blog": {"a.js": JS + GUARDED + f"app.get('/blog/authors',{LIST});\n"},
    "nobody asks for a login, and it is not an inside address": {"a.js": JS + f"app.get('/orders',{LIST});\n"},
    "in a test": {"tests/a.test.js": JS + GUARDED + OPEN_ADMIN},
    "in a comment": {"a.js": JS + GUARDED + "// " + OPEN_ADMIN},
    "flask decorator": {"a.py": FLASK + "@app.get('/admin/customers')\n@login_required\ndef customers():\n" + PY_LIST},
    "flask own decorator": {
        "a.py": FLASK + "@app.get('/admin/customers')\n@require_admin\ndef customers():\n" + PY_LIST
    },
    "flask role": {
        "a.py": FLASK + "@app.get('/admin/customers')\n@roles_required('admin')\ndef customers():\n" + PY_LIST
    },
    "flask jwt": {"a.py": FLASK + "@app.get('/admin/customers')\n@jwt_required()\ndef customers():\n" + PY_LIST},
    "flask session": {
        "a.py": FLASK
        + "@app.get('/admin/customers')\ndef customers():\n    if 'user' not in session:\n        abort(401)\n    session['seen'] = 1\n"
        + PY_LIST
    },
    "flask before request": {
        "a.py": FLASK
        + "@app.before_request\ndef gate():\n    check()\n\n\n@app.get('/admin/customers')\ndef customers():\n"
        + PY_LIST
    },
    "fastapi parameter": {
        "a.py": FAST + "@app.get('/admin/customers')\ndef customers(user=Depends(get_current_user)):\n" + FAST_LIST
    },
    "fastapi in several lines": {
        "a.py": FAST
        + "@app.get('/admin/customers')\ndef customers(\n    page: int = 1,\n    user: User = Depends(current_user),\n):\n"
        + FAST_LIST
    },
    "fastapi annotated": {
        "a.py": FAST
        + "@app.get('/admin/customers')\ndef customers(user: Annotated[User, Depends(get_current_active_user)]):\n"
        + FAST_LIST
    },
    "fastapi route dependency": {
        "a.py": FAST
        + "@app.get('/admin/customers', dependencies=[Depends(require_admin)])\ndef customers():\n"
        + FAST_LIST
    },
    "fastapi whole app": {
        "a.py": FAST.replace("FastAPI()", "FastAPI(dependencies=[Depends(verify)])")
        + "@app.get('/admin/customers')\ndef customers():\n"
        + FAST_LIST
    },
    "fastapi api key": {
        "a.py": FAST + "@app.get('/admin/customers')\ndef customers(api_key: str = Security(header)):\n" + FAST_LIST
    },
    "spring method": {"A.java": JAVA % ("", JAVA_LIST % ("@PreAuthorize(\"hasRole('ADMIN')\")\n  ", ""))},
    "spring class": {"A.java": JAVA % ('@Secured("ADMIN")\n', JAVA_LIST % ("", ""))},
    "spring principal": {"A.java": JAVA % ("", JAVA_LIST % ("", "@AuthenticationPrincipal User me"))},
    "spring security": {
        "S.java": "@Configuration class S { @Bean SecurityFilterChain f(HttpSecurity h) { return h.build(); } }",
        "A.java": JAVA % ("", JAVA_LIST % ("", "")),
    },
    "asp.net method": {"A.cs": CS % ("", "[Authorize] ")},
    "asp.net class": {"A.cs": CS % ('[Authorize(Roles = "Admin")]\n', "")},
    "asp.net rule for all": {
        "P.cs": "builder.Services.AddAuthorization(o => { o.FallbackPolicy = p; });\n",
        "A.cs": CS % ("", ""),
    },
    "laravel": {
        "routes/web.php": "<?php\nRoute::middleware(['auth'])->group(function () {\n  Route::get('/admin/customers', function () { $c = Customer::all(); return response()->json($c->pluck('email')); });\n});\n"
    },
    "laravel on the route": {
        "routes/web.php": "<?php\nRoute::get('/admin/customers', function () { $c = Customer::all(); return response()->json($c->pluck('email')); })->middleware('auth');\n"
    },
}


@pytest.mark.parametrize("name", OPEN)
def test_an_open_page_is_a_question(tmp_path, name):
    r = scan(tmp_path, OPEN[name])
    found = [f for f in r["findings"] if f["rule_id"] == RULE]
    assert len(found) == 1 and r["rule_status"][RULE] == "REVIEW", (r["rule_status"][RULE], r["errors"])
    assert "no login check was seen" in found[0]["evidence"]["snippet"]


@pytest.mark.parametrize("name", CLOSED)
def test_a_page_with_a_login_is_never_called_open(tmp_path, name):
    r = scan(tmp_path, CLOSED[name])
    assert not [f["evidence"] for f in r["findings"] if f["rule_id"] == RULE]
    assert r["rule_status"][RULE] not in ("FAIL", "PASS")


def test_there_are_at_least_50_look_alikes():
    assert len(CLOSED) >= 50


def test_what_could_not_be_followed_is_said(tmp_path):
    r = scan(tmp_path, CLOSED["app.use before it"])
    assert r["stats"]["repo"]["more_checks"][RULE]["could_not_confirm"] == ["/admin/orders"]
