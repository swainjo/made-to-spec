"""init and .made-to-spec.yml."""

import pytest

NAME = ".made-to-spec.yml"


@pytest.fixture
def fresh(files):
    (files.root / NAME).unlink()
    return files


def config(h):
    return (h.root / NAME).read_text()


def test_commands_need_a_config(fresh):
    result = fresh.run("list")
    assert result.code == 1
    assert "mts-setup" in result.err


def test_init_writes_the_config(fresh):
    result = fresh.ok("init", "--tracker", "files", "--execute")
    assert result["executed"] is True and result["item"] is None
    assert config(fresh) == "tracker: files\ndone_policy: explicit\n"
    assert fresh.ok("list") == {"items": []}


def test_init_needs_a_tracker_the_first_time(fresh):
    assert fresh.run("init", "--execute").code == 2


def test_init_writes_every_key(fresh):
    result = fresh.run("init", "--tracker", "linear", "--linear-team", "My Team",
                       "--done-policy", "on-merge", "--interview", "grilling",
                       "--cold-read", "egm", "--verify", "drive-app", "--state-in-review", "QA",
                       "--state-blocked", "On hold", "--execute")
    assert result.code == 0
    assert config(fresh) == (
        "tracker: linear\ndone_policy: on-merge\nlinear_team: My Team\n"
        "interview: grilling\ncold_read: egm\nverify: drive-app\nstate_in_review: QA\n"
        "state_blocked: On hold\n")


@pytest.mark.parametrize("value", ["manual", "none", "drive-app", "my-plugin:drive-app"])
def test_verify_takes_any_one_name(fresh, value):
    fresh.ok("init", "--tracker", "files", "--verify", value, "--execute")
    assert config(fresh) == f"tracker: files\ndone_policy: explicit\nverify: {value}\n"
    assert fresh.ok("list") == {"items": []}


def test_verify_is_not_needed_or_added(fresh):
    fresh.ok("init", "--tracker", "files", "--execute")
    assert "verify" not in config(fresh)
    assert fresh.ok("list") == {"items": []}


def test_init_twice_changes_nothing(fresh):
    args = ("init", "--tracker", "files", "--tracks-dir", "specs", "--execute")
    fresh.ok(*args)
    before = config(fresh)
    assert fresh.ok(*args)["plan"] == []
    assert fresh.ok("init", "--execute")["plan"] == []
    assert config(fresh) == before


def test_init_keeps_comments_and_other_keys(fresh):
    (fresh.root / NAME).write_text("# ours\ntracker: files  # local\n\ndone_policy: explicit # why\n")
    fresh.ok("init", "--done-policy", "on-merge", "--interview", "none", "--execute")
    assert config(fresh) == (
        "# ours\ntracker: files  # local\n\ndone_policy: on-merge # why\ninterview: none\n")


def test_changing_tracker_needs_the_flag(fresh, monkeypatch):
    monkeypatch.setattr(fresh.mts.GitHubTracker, "plan_setup",
                        lambda self, old: fresh.mts.Plan([], None))
    fresh.ok("init", "--tracker", "files", "--tracks-dir", "specs", "--execute")
    before = config(fresh)
    change = ("init", "--tracker", "github", "--github-repo", "o/r", "--execute")
    result = fresh.run(*change)
    assert result.code == 1 and "--change-tracker" in result.err
    assert config(fresh) == before
    fresh.ok(*change, "--change-tracker")
    assert config(fresh) == "tracker: github\ndone_policy: explicit\ngithub_repo: o/r\n"


@pytest.mark.parametrize("args", [
    ["--tracker", "jira"],
    ["--tracker", "linear"],
    ["--tracker", "github"],
    ["--tracker", "github", "--github-repo", "no-slash"],
    ["--tracker", "files", "--linear-team", "X"],
    ["--tracker", "files", "--done-policy", "never"],
    ["--tracker", "files", "--tracks-dir", "/tmp/x"],
    ["--tracker", "files", "--tracks-dir", "../x"],
    ["--tracker", "files", "--tracks-dir", "."],
    ["--tracker", "files", "--tracks-dir", ".git/x"],
    ["--tracker", "files", "--tracks-dir", ".GIT/x"],
    ["--tracker", "linear", "--linear-team", "x\udcff"],
    ["--tracker", "linear", "--linear-team", "a\nb: c"],
    ["--tracker", "linear", "--linear-team", "a #b"],
    ["--tracker", "linear", "--linear-team", " "],
    ["--tracker", "files", "--verify", "drive app"],
    ["--tracker", "files", "--verify", "drive\tapp"],
    ["--tracker", "files", "--verify", "drive\napp"],
    ["--tracker", "files", "--verify", "drive\n"],
    ["--tracker", "files", "--verify", ""],
])
def test_init_refuses_bad_values(fresh, args):
    result = fresh.run("init", *args, "--execute")
    assert result.code == 2
    assert result.err.startswith("error: ")
    assert not (fresh.root / NAME).exists()


@pytest.mark.parametrize("text", [
    "",
    "tracker files\n",
    "tracker: jira\n",
    "tracker: files\ntracker: files\n",
    "tracker: files\nnope: 1\n",
    "tracker: linear\n",
    "tracker: linear\nlinear_team: X\nstate_in_review: blocked\n",
    "tracker: linear\nlinear_team: X\nstate_in_review: QA\nstate_blocked: qa\n",
    "tracker: files\ntracks_dir: ../x\n",
    "tracker: files\n  nested: 1\n",
    "tracker: files\nverify: drive app\n",
    "tracker: files\nverify:\n",
])
def test_a_bad_config_is_refused(files, text):
    (files.root / NAME).write_text(text)
    result = files.run("list")
    assert result.code == 1
    assert NAME in result.err


def test_the_first_init_can_be_a_dry_run(fresh):
    before = fresh.fingerprint()
    result = fresh.ok("init", "--tracker", "files")
    assert result["executed"] is False and result["plan"]
    assert fresh.fingerprint() == before


def test_moving_the_folder_setting_away_from_existing_items_is_refused(files):
    files.create("A")
    move = ("init", "--tracks-dir", "specs", "--execute")
    result = files.run(*move)
    assert result.code == 1 and "docs/tracks" in result.err
    (files.root / "docs/tracks").rename(files.root / "specs")
    files.ok(*move)
    assert files.ok("list")["items"][0]["url"] == "specs/0001-a.md"


def test_a_linked_config_stays_a_link(files):
    real = files.root / "settings.yml"
    (files.root / NAME).rename(real)
    (files.root / NAME).symlink_to("settings.yml")
    files.ok("init", "--done-policy", "on-merge", "--execute")
    assert (files.root / NAME).is_symlink()
    assert real.read_text() == "tracker: files\ndone_policy: on-merge\n"


def test_windows_line_endings_are_kept(files):
    path = files.root / NAME
    path.write_bytes(b"tracker: files\r\n")
    files.ok("init", "--done-policy", "on-merge", "--execute")
    assert path.read_bytes() == b"tracker: files\r\ndone_policy: on-merge\r\n"
