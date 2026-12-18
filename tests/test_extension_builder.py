"""The guided editor uses real SDK rules and authenticated, document-bound snapshots."""
import json

import pytest

from anipresence_sdk.builder import map_pick, preview
from anipresence_sdk.packages import read_folder, read_package, validate_files
from anipresence_sdk.runtime import Runtime, collect_fixture
from anipresence_sdk.templates import template
from anipresence_sdk.testing import run
from src.ui.extension_studio import CreateExtensionDialog, ExtensionStudioDialog
from test_extension_developer import Session
from test_extension_studio import wait
from test_ui_effects import make_window


def test_mapping_preserves_fallbacks_and_boundaries():
    manifest, rules = validate_files(template("html5"))
    sample = {"field": "episode", "selector": "span.current", "text": "Episode 12.50",
              "matches": 1, "attribute": "aria-label"}
    mapped = map_pick(manifest, rules, sample, "After “Episode”")
    assert mapped["episode"][1:] == rules["episode"]
    assert map_pick(manifest, mapped, sample, "After “Episode”") == mapped
    context = {"url": "https://anime.example.com/watch/one", "title": "Sample Episode 1"}
    runtime = Runtime(manifest, mapped)
    assert preview(runtime, context, [sample])["result"]["episode"] == "12.50"
    assert runtime.evaluate(context)["episode"] == "1"
    clock = preview(runtime, {"url": context["url"], "players": [
        {"id": "main", "duration": 1200, "position": 91, "paused": False}]}, [])
    assert clock["result"] is None and clock["available_player"]["position"] == 91
    for changes in ({"field": "script"}, {"selector": "input"}, {"attribute": "value"}, {"matches": 2}):
        with pytest.raises(ValueError):
            map_pick(manifest, rules, dict(sample, **changes))
    with pytest.raises(ValueError, match="document.read"):
        map_pick(*validate_files(template("minimal")), sample)
    with pytest.raises(ValueError, match="player.read"):
        map_pick(*validate_files(template("minimal")), dict(sample, field="players", selector="video"))
    with pytest.raises(ValueError, match="watch path"):
        template("html5", watch_path="/watch/?secret=example")


def test_diagnostics_identify_condition_selector_transform_and_fallback_without_page_data():
    files = template("html5")
    runtime = Runtime(*validate_files(files))
    url = "https://anime.example.com/watch/hidden?token=private"
    report = runtime.explain({"url": url, "title": "private", "selectors": {"h1": []}})
    assert report["result"] is None
    checks = " ".join(report["diagnostics"])
    assert "title rule 1" in checks and "no public elements" in checks and "regex" in checks
    assert "private" not in checks and "hidden" not in checks
    assert "Page condition 1" in runtime.explain({"url": "https://anime.example.com/browse"})["diagnostics"][0]
    fixture = json.loads(files["fixtures/example.json"])
    fixture.update(html="<title>Private Episode 1</title>")
    files["fixtures/example.json"] = json.dumps(fixture).encode()
    failure = run(files)["results"][0]
    assert not failure["passed"] and "title rule 2 (title): matched." in failure["diagnostics"]
    assert "Private" not in str(failure["diagnostics"])


def test_preview_binding_and_attribute_are_single_target_and_permission_checked(tmp_path):
    env = Session(tmp_path)
    service = env.service
    target, = service.targets(env.identity, env.plan, 1)
    assert "private-query" not in str(target)
    args = (env.identity, env.plan, "7", 1)
    with pytest.raises(ValueError, match="attribute"):
        service.start_picker(*args, field="episode", attribute="value")
    env.payload["readerVersion"] = "2.1.0"
    env.bridge.report({"extensionVersion": "2.2.0", "tabs": [env.payload]})
    with pytest.raises(ValueError, match="refresh this tab"):
        service.start_picker(*args, field="players")
    env.payload["readerVersion"] = "2.2.0"
    env.bridge.report({"extensionVersion": "2.1.0", "tabs": [env.payload]})
    with pytest.raises(ValueError, match="refresh this tab"):
        service.start_picker(*args, field="episode", attribute="aria-label")
    env.bridge.report({"extensionVersion": "2.2.0", "tabs": [env.payload]})
    identity = service.start_picker(*args, binding=target["binding"], field="episode", attribute="aria-label")
    assert service.actions()[0]["attribute"] == "aria-label"
    with pytest.raises(ValueError, match="attribute"):
        service.accept(env.reply(identity))
    service.accept(env.reply(identity, attribute="aria-label"))
    picked = service.result(identity)
    assert picked["field"] == "episode" and picked["attribute"] == "aria-label"
    env.bridge.report({"tabs": [dict(env.payload, url=env.payload["url"]+"-changed")]})
    assert not service.valid_capture(picked)
    with pytest.raises(ValueError, match="changed"):
        service.capture(*args, binding=target["binding"])
    with pytest.raises(ValueError, match="changed"):
        service.start_picker(*args, binding=target["binding"])


def test_builder_creates_previews_maps_reloads_and_packages_without_json_edits(make_window, tmp_path, monkeypatch):
    app, owner = make_window(anilist_username="Alice", smooth_animations=False)
    ctrl = owner.controller
    wizard = CreateExtensionDialog(owner)
    wizard.identity.setText("guided-test")
    wizard.name.setText("Guided test")
    wizard.watch_path.setText("/play/")
    wizard.directory.setText(str(tmp_path))
    wizard.generate(); wait(wizard.task)
    studio = ExtensionStudioDialog(owner, wizard.project)
    wait(studio.task)
    studio.timer.stop()  # Explicit ticks below stand in for the UI timer.
    page = studio.builder
    assert studio.tabs.currentWidget() is page
    studio.development.setChecked(True)
    studio.import_project(); wait(studio.task)
    assert not studio.manager().installed()["guided-test"]["body"]["enabled"]
    page.enable.click(); wait(studio.task)
    ctrl.integrations.refresh("Alice")
    runtime = ctrl.integrations.sdk["guided-test"]
    assert runtime.manifest["name"] == "Guided test"
    url = "https://anime.example.com/play/one?token=not-exported"

    def report(position, title="Live title"):
        context = collect_fixture(runtime, url,
            f'<h1>{title}</h1><span class="current">Episode 12.50</span>',
            players=[{"id": "trailer", "position": 1, "duration": 5000, "paused": False},
                     {"id": "main", "position": position, "duration": 1440, "paused": True, "rate": 1.5}])
        context.update(plan=runtime.plan_id, scope=ctrl.integrations.scope)
        ctrl.extension.report({"extensionVersion": "2.2.0", "tabs": [
            {"tab": "3", "documentID": "doc", "url": url, "readerVersion": "2.2.0",
             "extensionData": {"guided-test": context}}]})

    report(30)
    studio.find_targets(); wait(studio.task)
    assert page.targets.count() == 1 and "not-exported" not in page.targets.currentText()
    page.live.setChecked(True); wait(page.task)
    assert "Live title" in page.output.toPlainText()

    def pick(field, selector, text, **extra):
        page.field.setCurrentIndex(page.field.findData(field))
        page.pick.click(); wait(studio.task)
        assert ctrl.extension_developer.actions()[0]["field"] == field
        ctrl.extension_developer.accept(dict(id=studio.picker_id, tab="3", document="doc", url=url,
                                             status="picked", selector=selector, matches=1, text=text, **extra))
        studio.watch_tick(); wait(page.task)
        assert page.use.isEnabled()
        if field == "episode":
            page.cleanup.setCurrentText("After “Episode”")
        page.use.click(); wait(page.task)

    pick("episode", "span.current", "Episode 12.50")
    assert "span.current" in page.mapping.text()
    pick("players", "video.main", "", player_id="main")
    output = page.output.toPlainText()
    assert "Episode: 12.50" in output and "Paused · 1.5×" in output
    assert "Current time: 0:00:30" in output and "Duration: 0:24:00" in output
    assert "not-exported" not in output and "clicked samples" in output
    report(65, "Fresh title")
    studio.watch_tick(); wait(page.task)
    assert "Fresh title" in page.output.toPlainText() and "0:01:05" in page.output.toPlainText()
    assert "span.current" not in (wizard.project / "rules.json").read_text()
    studio.test(); wait(studio.task)
    assert json.loads(studio.results.toPlainText())["tests"]["passed"]
    studio.reload.setChecked(True)
    studio.save(); wait(studio.task)
    assert not page.output.toPlainText() and not page.samples
    files = read_folder(wizard.project)
    rules = json.loads(files["rules.json"])
    assert rules["players"] == ["video.main"] and rules["episode"][0]["key"] == "span.current"
    assert "Live title" not in str(rules) and "Episode 12.50" not in str(rules)
    ctrl.integrations.refresh("Alice")
    runtime = ctrl.integrations.sdk["guided-test"]
    assert runtime.rules == rules
    report(80)
    studio.find_targets(); wait(studio.task)
    studio.tabs.setCurrentWidget(page)
    page.live.setChecked(True); wait(page.task)
    assert "Episode: 12.50" in page.output.toPlainText() and "clicked samples" not in page.output.toPlainText()
    ctrl.set_incognito(True)
    studio.watch_tick()
    assert not page.live.isChecked() and not page.output.toPlainText() and not page.targets.count()
    output = tmp_path / "guided.apext"
    monkeypatch.setattr("src.ui.extension_studio.QFileDialog.getSaveFileName", lambda *_: (str(output), ""))
    studio.package(); wait(studio.task)
    assert read_package(output.read_bytes())["files"] == files
    studio.reject()
    wizard.deleteLater(); studio.deleteLater()
