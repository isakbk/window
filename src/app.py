import apks_pytoon.android
import apks_pytoon.windows
import apks_pytoon.mac
import apks_pytoon.linux
import apks_pytoon.ios

app = App("My Form")


class TestForm(Component):
    def send(self, ev):
        photo = ev.file("photo")
        doc = ev.file("doc")
        if not photo or not doc:
            ev.id("msg").text("Choose a photo and a file (max 5 MB total).")
            return
        photo.save()
        doc.save()
        ev.id("msg").text(f"Uploaded: {photo.name}, {doc.name}")

    def render(self):
        return div(
            h2("Test Form"),
            form(
                label("Email", input_(type="email", id="email", required=True)),
                label("Photo", input_(type="file", id="photo", accept="image/*")),
                label("File", input_(type="file", id="doc")),
                button("Submit", type="submit"),
                on_submit=self.send,
            ),
            p("", id="msg"),
        )



    


@app.page("/", title="Form")
def home():
    return main(TestForm())