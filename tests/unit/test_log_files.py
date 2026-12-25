"""Personal data written to a file that is used as a log is no "Passed" (CODE-SEC-002), in the six languages that are read
by syntax tree. The look-alikes were written first: exports, uploads, templates, caches, counters and settings. Made-up code."""

import pytest
from code_trust_helpers import findings, outcome, scan

RULE = "CODE-SEC-002"

LOGGED = {
    "php_one_field": ("k.php", "<?php\nfile_put_contents('/tmp/kyc.log', $_POST['aadhaar'], FILE_APPEND);\n"),
    "php_whole_form": ("k.php", "<?php\nfile_put_contents('/tmp/kyc.log', print_r($_POST, true), FILE_APPEND);\n"),
    "php_fwrite": ("k.php", "<?php\n$fh = fopen('logs/debug.txt', 'a');\nfwrite($fh, $_POST['aadhaar']);\n"),
    "python_one_field": ("k.py", 'def save(form):\n    open("/tmp/kyc.log", "a").write(form["aadhaar"])\n'),
    "python_with": (
        "k.py",
        'def save(form):\n    with open("debug/kyc.txt", "a") as fh:\n        fh.write(form["aadhaar"])\n',
    ),
    "python_whole_form": (
        "k.py",
        'from flask import request\ndef save():\n    open("/tmp/kyc.log", "a").write(str(request.form))\n',
    ),
    "js_one_field": ("k.js", "const fs = require('fs');\nfs.appendFileSync('/tmp/kyc.log', req.body.aadhaar);\n"),
    "js_whole_form": (
        "k.js",
        "const fs = require('fs');\nfs.appendFileSync('/tmp/kyc.log', JSON.stringify(req.body));\n",
    ),
    "java_one_field": (
        "K.java",
        'class K { void save(User user) throws Exception { Files.writeString(Path.of("/tmp/kyc.log"), '
        "user.getAadhaar(), StandardOpenOption.APPEND); } }\n",
    ),
    "go_one_field": (
        "k.go",
        'package k\nimport "os"\nfunc save(user User) { os.WriteFile("/tmp/kyc.log", []byte(user.Aadhaar), 0600) }\n',
    ),
    "csharp_one_field": (
        "K.cs",
        'class K { void Save(User user) { File.AppendAllText("/tmp/kyc.log", user.Aadhaar); } }\n',
    ),
}

ORDINARY = {
    "php_counter": ("c.php", "<?php\nfile_put_contents('/tmp/hits.log', $count + 1);\n"),
    "php_template": ("c.php", "<?php\nfile_put_contents('views/home.html', $html);\n"),
    "php_cache": ("c.php", "<?php\nfile_put_contents('cache/menu.json', json_encode($menu));\n"),
    "python_settings": ("c.py", 'def save(theme):\n    open("settings.ini", "w").write(theme)\n'),
    "python_job_log": ("c.py", 'def done(n):\n    open("/var/log/job.log", "a").write(f"{n} rows done")\n'),
    "js_build": ("c.js", "const fs = require('fs');\nfs.writeFileSync('dist/app.js', bundle);\n"),
    "java_counter": (
        "C.java",
        'class C { void save(int n) throws Exception { Files.writeString(Path.of("/tmp/n.log"), "" + n); } }\n',
    ),
    "go_cache": (
        "c.go",
        'package c\nimport "os"\nfunc save(menu []byte) { os.WriteFile("cache/menu.json", menu, 0600) }\n',
    ),
    "csharp_template": ("C.cs", 'class C { void Save(string html) { File.WriteAllText("home.html", html); } }\n'),
}

EXPORTS = {
    "php_export": ("e.php", "<?php\nfile_put_contents('exports/members.csv', $member->aadhaar);\n"),
    "python_export": ("e.py", 'def export(user):\n    open("exports/members.csv", "w").write(user.aadhaar)\n'),
    "js_export": ("e.js", "const fs = require('fs');\nfs.writeFileSync('exports/members.csv', user.aadhaar);\n"),
}


@pytest.mark.parametrize("name", LOGGED)
def test_personal_data_in_a_file_that_is_a_log_is_for_a_person_to_judge(name):
    path, text = LOGGED[name]
    r = scan({path: text}, base={})
    assert outcome(r, RULE) == "Needs Review"
    assert [f for f in findings(r, RULE) if path in str(f)]


@pytest.mark.parametrize("name", ORDINARY)
def test_an_ordinary_file_is_no_alarm(name):
    path, text = ORDINARY[name]
    assert not findings(scan({path: text}, base={}), RULE)


@pytest.mark.parametrize("name", EXPORTS)
def test_an_export_is_not_called_a_log(name):
    path, text = EXPORTS[name]
    assert not findings(scan({path: text}, base={}), RULE)


@pytest.mark.parametrize(
    "path,text",
    [
        ("u.php", "<?php\nfunction put($target, $data) { file_put_contents($target, $data, FILE_APPEND); }\n"),
        ("u.py", 'def put(target, data):\n    open(target, "a").write(data)\n'),
        ("u.js", "const fs = require('fs');\nfunction put(target, data) { fs.appendFileSync(target, data); }\n"),
    ],
)
def test_a_file_write_that_cannot_be_judged_is_never_a_pass(path, text):
    assert outcome(scan({path: text}, base={}), RULE) not in ("Passed", "Failed")


# ---------------------------------------------------------------- 36 real cases and 60 look-alikes, measured once before any change
J = lambda body: "class K { void s(User user, String name) throws Exception { " + body + " } }\n"
G = lambda body: (
    'package k\nimport ("os"; "fmt"; "encoding/json")\nfunc s(user User, r *http.Request) { ' + body + " }\n"
)
C = lambda body: "class K { void S(User user, string name) { " + body + " } }\n"
F = "const fs = require('fs');\n"
MORE_LOGGED = {
    "php": [
        "file_put_contents(LOG_DIR . '/errors.txt', $user->email . \"\\n\", FILE_APPEND);",
        "define('LOG_FILE', '/var/www/app.log'); file_put_contents(LOG_FILE, json_encode($_REQUEST), FILE_APPEND | LOCK_EX);",
        "$f = fopen('debug.txt', 'a+'); fputs($f, date('c') . ' ' . $request->input('mobile_number')); fclose($f);",
        "$log = '/tmp/' . date('Ymd') . '.txt'; file_put_contents($log, serialize($_POST));",
        "$line = 'pan=' . $_POST['pan_number']; file_put_contents('trace/req.txt', $_POST['pan_number'], FILE_APPEND);",
        "Storage::append('logs/kyc.txt', $customer->aadhaar);",
    ],
    "js": [
        F + "fs.appendFile('requests.log', JSON.stringify(req.body), () => {});",
        "import { appendFileSync } from 'fs';\nconst LOG = './logs/app.txt';\nappendFileSync(LOG, `${user.email}\\n`);",
        F + "const out = fs.createWriteStream('access.log', { flags: 'a' });\nout.write(user.phone + '\\n');",
        "import fs from 'fs/promises';\nawait fs.appendFile('debug.txt', user.aadhaarNumber);",
        F + "fs.writeFileSync(path.join(os.tmpdir(), 'last.txt'), JSON.stringify(req.body));",
        F + "function logLine(msg) { fs.appendFileSync('app.log', msg); }\nlogLine(user.email);",
    ],
    "py": [
        'LOG = "/var/log/kyc.log"\ndef s(user):\n    with open(LOG, "a") as f:\n        f.write(f"{user.email}\\n")\n',
        'import json\ndef s(request):\n    with open("debug.json.txt", "a") as f:\n        json.dump(request.json, f)\n',
        'from pathlib import Path\ndef s(user):\n    Path("logs/last.txt").write_text(user.phone_number)\n',
        'def s(request):\n    fh = open("/tmp/form.txt", "a")\n    fh.write(request.form.get("aadhaar"))\n',
        'def log_line(msg):\n    with open("app.log", "a") as f:\n        f.write(msg)\ndef s(user):\n    log_line(user.email)\n',
        'class A:\n    def s(self, customer):\n        self.log_file.write("x " + customer.pan_number)\n',
    ],
    "java": [
        J('FileWriter w = new FileWriter("app.log", true); w.write(user.getEmail());'),
        J('PrintWriter p = new PrintWriter(new FileWriter("debug.txt", true)); p.println(user.getPhoneNumber());'),
        J(
            'try (BufferedWriter b = new BufferedWriter(new FileWriter("/tmp/trace.txt", true))) { b.write(user.getAadhaar()); }'
        ),
        J('Files.write(Paths.get("logs/kyc.txt"), user.getPanNumber().getBytes(), StandardOpenOption.APPEND);'),
        'class K { static final String LOG_PATH = "/var/app/app.log"; void s(User user) throws Exception { Files.writeString(Path.of(LOG_PATH), user.getEmail()); } }\n',
        J('FileUtils.writeStringToFile(new File("dump.txt"), user.getEmail(), "UTF-8", true);'),
    ],
    "go": [
        G('f, _ := os.OpenFile("app.log", os.O_APPEND|os.O_CREATE|os.O_WRONLY, 0600); f.WriteString(user.Email)'),
        G('f, _ := os.OpenFile("debug.txt", os.O_APPEND, 0600); fmt.Fprintf(f, "%s", user.Phone)'),
        G('f, _ := os.Create("/tmp/last.txt"); f.Write([]byte(user.Aadhaar))'),
        G('b, _ := json.Marshal(user); os.WriteFile("logs/user.txt", b, 0600)'),
        G('f, _ := os.OpenFile("trace.txt", os.O_APPEND, 0600); f.WriteString(r.FormValue("aadhaar"))'),
        G("logFile, _ := os.OpenFile(path, os.O_APPEND, 0600); fmt.Fprintln(logFile, user.PanNumber)"),
    ],
    "cs": [
        C('File.AppendAllText("logs/app.txt", $"{user.Email}\\n");'),
        C('using var w = new StreamWriter("debug.txt", true); w.WriteLine(user.PhoneNumber);'),
        C('File.AppendAllLines("trace.txt", new[] { user.Aadhaar });'),
        C('using (var w = File.AppendText("app.log")) { w.WriteLine(user.PanNumber); }'),
        'class K { const string LogPath = "/var/app.log"; void S(User user) { File.WriteAllText(LogPath, user.Email); } }\n',
        C("File.AppendAllText(logFile, JsonSerializer.Serialize(user));"),
    ],
}
MORE_ORDINARY = {
    "php": [
        "file_put_contents('uploads/' . $name, $content);",
        "file_put_contents('exports/users.csv', $user->email, FILE_APPEND);",
        "file_put_contents('blog/post.html', $user->email);",
        "file_put_contents(storage_path('app/invoices/' . $id . '.pdf'), $pdf);",
        "file_put_contents('config/mail.php', $user->email);",
        "$fh = fopen('php://output', 'w'); fwrite($fh, $user->email);",
        "$fh = fopen('php://temp', 'r+'); fwrite($fh, $user->email);",
        "file_put_contents('/tmp/count.log', $n);",
        "file_put_contents('app.log', date('c') . ' job started', FILE_APPEND);",
        "error_log($errors['email']);",
    ],
    "js": [
        F + "fs.writeFileSync('package.json', JSON.stringify(pkg));",
        F + "fs.writeFile('public/catalog.json', JSON.stringify(user), cb);",
        F + "fs.writeFileSync('invoice.pdf', customer.email);",
        F + "fs.appendFileSync('app.log', `started ${new Date()}`);",
        F + "fs.writeFileSync(uploadPath, user.photo);",
        "res.write(user.email);",
        "process.stdout.write('done');",
        F + "const s = fs.createWriteStream('exports/users.csv'); s.write(user.email);",
        "dialog.write(user.email);",
        "console.log(labels['email']);",
    ],
    "py": [
        'def s(user):\n    open("exports/users.csv", "a").write(user.email)\n',
        'def s(user):\n    with open("templates/mail.html", "w") as f:\n        f.write(user.email)\n',
        'def s(n):\n    open("app.log", "a").write(f"rows: {n}")\n',
        "def s(response, user):\n    response.write(user.email)\n",
        'from pathlib import Path\ndef s(user):\n    Path("cache/user.json").write_text(user.email)\n',
        "import io\ndef s(user):\n    buf = io.StringIO()\n    buf.write(user.email)\n",
        'def s(user):\n    with open(upload_path, "wb") as f:\n        f.write(user.photo)\n',
        'import json\ndef s(settings):\n    json.dump(settings, open("settings.json", "w"))\n',
        'def s(user):\n    open("app.log", "a").write(mask(user.email))\n',
        "def s(user, blog_file):\n    blog_file.write(user.email)\n",
    ],
    "java": [
        J('Files.write(Paths.get("uploads/" + name), bytes);'),
        J('Files.writeString(Path.of("export/users.csv"), user.getEmail());'),
        J("response.getWriter().write(user.getEmail());"),
        J('FileWriter w = new FileWriter("report.html"); w.write(user.getEmail());'),
        J("System.out.flush();"),
        J("PrintWriter p = new PrintWriter(socket.getOutputStream()); p.println(user.getEmail());"),
        J('FileWriter w = new FileWriter("app.log", true); w.write("started");'),
        J("StringWriter w = new StringWriter(); w.write(user.getEmail());"),
        J('Files.writeString(Path.of("app.log"), Masker.mask(user.getEmail()));'),
        J('FileOutputStream o = new FileOutputStream("photo.jpg"); o.write(user.getPhoto());'),
    ],
    "go": [
        G('os.WriteFile("config.yaml", data, 0600)'),
        G('os.WriteFile("exports/users.csv", []byte(user.Email), 0600)'),
        G('fmt.Fprintf(w, "%s", user.Email)'),
        G('f, _ := os.Create("report.pdf"); f.Write([]byte(user.Email))'),
        G('f, _ := os.OpenFile("app.log", os.O_APPEND, 0600); f.WriteString("started")'),
        G('os.WriteFile("cache/user.json", []byte(user.Email), 0600)'),
        G('f, _ := os.Create("uploads/x.png"); f.Write(user.Photo)'),
        G("var b bytes.Buffer; b.WriteString(user.Email)"),
        G('os.WriteFile("logs/n.txt", []byte(strconv.Itoa(n)), 0600)'),
        G('os.WriteFile("app.log", []byte(maskEmail(user.Email)), 0600)'),
    ],
    "cs": [
        C('File.WriteAllText("appsettings.json", json);'),
        C('File.WriteAllText("exports/users.csv", user.Email);'),
        C('File.WriteAllBytes("photo.jpg", user.Photo);'),
        C('File.AppendAllText("app.log", "started");'),
        C("using var w = new StreamWriter(Response.Body); w.WriteLine(user.Email);"),
        C('using var w = new StreamWriter("report.html"); w.WriteLine(user.Email);'),
        C("Response.Write(user.Email);"),
        C('File.WriteAllText("templates/mail.cshtml", user.Email);'),
        C('File.AppendAllText("app.log", Mask(user.Email));'),
        C('File.WriteAllText("cache/user.json", user.Email);'),
    ],
}
EXT = {"php": "php", "js": "js", "py": "py", "java": "java", "go": "go", "cs": "cs"}


def text(lang, body):
    return ("<?php\n" + body + "\n") if lang == "php" else body


def _files(group):
    return {f"{l}{i:02d}.{EXT[l]}": text(l, b) for l, bodies in group.items() for i, b in enumerate(bodies)}


def test_more_real_cases_are_all_found():
    files = _files(MORE_LOGGED)
    hit = str(findings(scan(files, base={}), RULE))
    assert len(files) == 36 and [p for p in files if p not in hit] == []


def test_more_look_alikes_are_quiet_and_take_no_pass_away():
    """An export, an upload, a cache or a masked value alone must not lead to "could not confirm" either."""
    files = _files(MORE_ORDINARY)
    r = scan(files, base={})
    assert len(files) == 60 and not findings(r, RULE)
    assert outcome(r, RULE) == "Passed"


ASKED = {
    "a.php": "<?php\nerror_log($_POST['aadhaar']);\n",
    "b.php": "<?php\n$this->logger->info('x', ['a' => $_POST['mobile_number']]);\n",
    "c.js": "console.log(req.body['aadhaar']);\n",
    "D.cs": 'class K { void S() { _logger.LogInformation(Request.Form["aadhaar"]); } }\n',
    "E.java": 'class K { void s(HttpServletRequest request) { logger.info(request.getParameter("aadhaar")); } }\n',
    "f.go": 'package k\nfunc s(r *http.Request) { log.Println(r.FormValue("aadhaar")) }\n',
    "g.py": 'import logging\ndef s(request):\n    logging.info(request.form.get("aadhaar"))\n',
}
NOT_ASKED = {
    "a.php": "<?php\nerror_log($errors['aadhaar']);\n",
    "b.js": "console.log(labels['email'], messages['phone']);\n",
    "c.py": 'import logging\ndef s(settings):\n    logging.info(settings.get("email"))\n',
    "D.cs": 'class K { void S() { _logger.LogInformation(_localizer["email"]); } }\n',
}


def test_a_field_named_in_brackets_counts_for_a_request_and_not_for_a_label():
    hit = str(findings(scan(ASKED, base={}), RULE))
    assert [p for p in ASKED if p not in hit] == []
    assert not findings(scan(NOT_ASKED, base={}), RULE)


def _says(files):
    r = scan(files, base={})
    assert outcome(r, RULE) not in ("Passed", "Failed")
    return str(r["checks"][RULE])


def test_places_that_cannot_be_judged_are_one_line_for_the_project_with_their_number():
    body = "const fs = require('fs');\nfunction put(target, data) { fs.appendFileSync(target, data); }\n"
    said = _says({f"u{i}.js": body for i in range(9)})
    assert said.count("used as a log") == 1 and "and 7 more" in said


def test_personal_data_in_a_file_without_a_known_name_is_not_a_pass():
    assert "could not see whether that file is a log" in _says(
        {"u.js": "const fs = require('fs');\nfs.writeFileSync(target, user.email);\n"}
    )


def test_a_function_of_another_file_that_writes_a_log_is_followed():
    files = {
        "log.js": "const fs = require('fs');\nexports.note = function note(msg) { fs.appendFileSync('app.log', msg); };\n",
        "a.js": "const { note } = require('./log');\nnote(user.aadhaar);\n",
        "b.js": "const { note } = require('./log');\nnote('started');\n",
    }
    r = scan(files, base={})
    hit = str(findings(r, RULE))
    assert outcome(r, RULE) == "Needs Review" and "a.js" in hit and "b.js" not in hit
