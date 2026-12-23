"""Вход и запросы с настоящими токенами форм."""
from html.parser import HTMLParser


class Tokens(HTMLParser):
    token = None

    def handle_starttag(self, tag, attrs):
        fields = dict(attrs)
        if tag == "input" and fields.get("name") == "csrf_token":
            self.token = fields.get("value")


def csrf(client, path="/"):
    response = client.get(path)
    assert response.status_code == 200
    parser = Tokens()
    parser.feed(response.get_data(as_text=True))
    assert parser.token
    return parser.token


def post(client, path, **fields):
    token = csrf(client, path if path in ("/register", "/login") else "/")
    return client.post(path, data={"csrf_token": token, **fields})


def login(app, username):
    client = app.test_client()
    response = post(client, "/login", username=username, password=app.config["DEMO_PASSWORD"])
    assert response.status_code == 302
    assert client.get("/dashboard", follow_redirects=True).status_code == 200
    return client


def register(app, username, **fields):
    client = app.test_client()
    response = post(client, "/register", username=username, password=app.config["DEMO_PASSWORD"],
                    **fields)
    assert response.status_code == 302
    return login(app, username)
