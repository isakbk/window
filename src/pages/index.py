title = "Home"


def page():
    return main(
        h1("Home"),
        p("Welcome! This is a test app."),
        a("Open the test form", to="/form"),
    )