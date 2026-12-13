from handlers import api, compare, extract

EVENT = {"bucket": "b", "key": "vendors/v1/2026/r1/report.pdf", "vendorId": "v1", "reportId": "r1"}


def test_step_placeholders_return_the_keys_the_state_machine_selects() -> None:
    assert "extractionKey" in extract.handler(EVENT, None)
    assert "status" in compare.handler(EVENT, None)


def test_api_placeholder_returns_501() -> None:
    assert api.handler({}, None)["statusCode"] == 501
