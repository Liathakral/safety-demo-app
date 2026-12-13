from tests.conftest import upload


def test_health_ok(client):
    r = client.get("/health")
    assert r.status_code == 200
    assert r.json() == {"status": "ok", "queue_size": 0, "detector": "KeywordStubDetector"}


def test_index_page_is_served(client):
    r = client.get("/")
    assert r.status_code == 200
    assert "Site safety inbox" in r.text


def test_clean_photo_creates_no_findings_or_alerts(client, queue, png_bytes):
    r = upload(client, "clear-site-1.png", png_bytes)
    assert r.status_code == 201
    body = r.json()
    assert body["findings"] == [] and body["alerts"] == []
    assert body["max_severity"] == "none"
    assert queue.size() == 0


def test_serious_hazard_creates_finding_alert_and_queue_message(client, queue, png_bytes):
    r = upload(client, "no-helmet-gate2.png", png_bytes)
    assert r.status_code == 201
    body = r.json()
    assert [f["code"] for f in body["findings"]] == ["NO_HELMET"]
    assert body["max_severity"] == "high"
    [alert] = body["alerts"]
    assert alert["status"] == "queued"
    assert "ヘルメット未着用" in alert["message"]
    assert queue.pop(timeout=1) == {"alert_id": alert["id"]}


def test_low_severity_finding_is_recorded_but_does_not_alert(client, queue, png_bytes):
    body = upload(client, "cluttered-corridor.png", png_bytes).json()
    assert body["max_severity"] == "medium"
    assert len(body["findings"]) == 1
    assert body["alerts"] == []
    assert queue.size() == 0


def test_multiple_hazards_report_the_worst_severity(client, png_bytes):
    body = upload(client, "no-helmet-open-edge.png", png_bytes).json()
    assert body["max_severity"] == "critical"
    assert len(body["alerts"]) == 2


def test_non_image_is_rejected(client):
    r = upload(client, "notes.txt", b"hello", "text/plain")
    assert r.status_code == 415


def test_empty_file_is_rejected(client):
    assert upload(client, "empty.png", b"").status_code == 415


def test_oversized_file_is_rejected(client, settings):
    r = upload(client, "big.png", b"x" * (settings.max_upload_bytes + 1))
    assert r.status_code == 413


def test_path_components_are_stripped_from_file_names(client, png_bytes):
    body = upload(client, "../../etc/no-helmet.png", png_bytes).json()
    assert body["filename"] == "no-helmet.png"


def test_list_is_newest_first_and_respects_limit(client, png_bytes):
    for name in ("a.png", "b.png", "c.png"):
        upload(client, name, png_bytes)
    names = [i["filename"] for i in client.get("/api/inspections").json()]
    assert names == ["c.png", "b.png", "a.png"]
    assert len(client.get("/api/inspections?limit=2").json()) == 2
    assert client.get("/api/inspections?limit=0").status_code == 422


def test_get_one_inspection_and_404(client, png_bytes):
    created = upload(client, "open-edge.png", png_bytes).json()
    r = client.get(f"/api/inspections/{created['id']}")
    assert r.status_code == 200 and r.json()["findings"][0]["code"] == "OPEN_EDGE"
    assert client.get("/api/inspections/9999").status_code == 404


def test_alert_status_filter_and_validation(client, png_bytes):
    upload(client, "no-helmet.png", png_bytes)
    assert len(client.get("/api/alerts?status=queued").json()) == 1
    assert client.get("/api/alerts?status=delivered").json() == []
    assert client.get("/api/alerts?status=bogus").status_code == 422


def test_health_is_503_when_queue_is_down(client, queue, monkeypatch):
    def broken():
        raise ConnectionError("redis down")

    monkeypatch.setattr(queue, "size", broken)
    r = client.get("/health")
    assert r.status_code == 503
    assert r.json()["problems"] == ["queue"]


def test_upload_still_succeeds_when_queue_is_down(client, queue, monkeypatch, png_bytes):
    def broken(payload):
        raise ConnectionError("redis down")

    monkeypatch.setattr(queue, "push", broken)
    r = upload(client, "no-helmet.png", png_bytes)
    assert r.status_code == 201
    # The alert is saved and stays "queued", so it is not silently lost.
    assert r.json()["alerts"][0]["status"] == "queued"
    assert len(client.get("/api/alerts?status=queued").json()) == 1
