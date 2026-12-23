title = "Account"


def page(s):
    acc = s["account"]
    if not acc["email"]:
        return main(h1("Account"), p("No data yet."), a("Fill the form", to="/form"))
    return main(
        h1("Account"),
        p("Email: ", acc["email"]),
        p("Photo: ", acc["photo"]),
        p("File: ", acc["file"]),
    )