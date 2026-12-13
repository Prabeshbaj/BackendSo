from handlers import api


def test_api_placeholder_returns_501() -> None:
    assert api.handler({}, None)["statusCode"] == 501
