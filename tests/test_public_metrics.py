from fastapi.testclient import TestClient
from core import app, auth, public_metrics


def test_metrics_and_contact(monkeypatch,tmp_path):
    monkeypatch.setenv("RAILWAY_VOLUME_MOUNT_PATH", str(tmp_path))
    c=TestClient(app.app,base_url="https://nexux.cl",follow_redirects=False)
    private="https://trading.nexux.cl/nexux-metrics"
    headers={"Origin":"https://nexux.cl"}
    lead={"email":"sample@example.org","website":"","service":"1"}
    assert c.post('/request-review',data=lead).status_code==403
    assert c.post('/request-review',data=dict(lead,website='spam'),headers=headers).status_code==400
    assert c.post('/request-review',data=dict(lead,email='<script>'),headers=headers).status_code==400
    for _ in range(2):
        assert c.post('/request-review',data=lead,headers=headers).status_code==201
    for page in public_metrics.PAGES:
        assert c.post('/activity',data=dict(event='view',page=page),headers=headers).status_code==204
    assert len(public_metrics.PAGES)==32
    assert c.post('/activity',data=dict(event='request',page='/'),headers=headers).status_code==400
    assert c.post('/activity',data=dict(event='view',page='/admin'),headers=headers).status_code==400
    assert c.get('/nexux-metrics').status_code==404
    monkeypatch.setattr(auth,'enabled',lambda:True)
    monkeypatch.setattr(auth,'current_user',lambda r:None)
    assert c.get(private).status_code==303
    monkeypatch.setattr(auth,'current_user',lambda r:dict(uid=2,role='user'))
    assert c.get(private).status_code==403
    monkeypatch.setattr(auth,'current_user',lambda r:dict(uid=1,role='admin'))
    res=c.get(private)
    assert res.status_code==200 and 'no-store' in res.headers['cache-control']
    assert res.text.count('sample@example.org')==1
    assert 'Comparación' in res.text and '<td>32</td>' in res.text
    with public_metrics.storage() as db:
        db.execute("update inquiries set created='2020-01-01'")
    assert 'sample@example.org' not in c.get(private).text
