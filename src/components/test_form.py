class TestForm(Component):
    style = css(
        rule(".box", bg="white", pad=16, radius=12, shadow=True),
        rule(".box button", w="100%", m=(12, 0)),
    )

    def send(self, ev):
        email = ev.get("email", "")
        photo = ev.get("photo", "").split("\\")[-1]   # file name only
        doc = ev.get("doc", "").split("\\")[-1]

        if not photo or not doc:
            ev.id("msg").text("Please choose a photo and a file.")
            return

        ev.state["account"].update(email=email, photo=photo, file=doc)
        ev.id("msg").text("Saved! Now open the Account page.")

    def render(self):
        return div(
            h2("Test Form"),
            form(
                label("Email", input_(type="email", id="email", name="email", required=True)),
                label("Photo", input_(type="file", id="photo", name="photo", accept="image/*")),
                label("File", input_(type="file", id="doc", name="doc")),
                button("Submit", type="submit"),
                on_submit=self.send,
            ),
            p("", id="msg"),
            cls="box",
        )