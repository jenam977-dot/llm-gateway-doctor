from llm_gateway_doctor.core import classify_error, render, CheckResult
def test_classify():
    assert "auth" in classify_error(401)
    assert "rate" in classify_error(429)
    assert "server" in classify_error(503)
    assert "network" in classify_error(None)
def test_render():
    out=render([CheckResult("models",True,200,12.3,"5 models")])
    assert out.startswith("PASS models")
