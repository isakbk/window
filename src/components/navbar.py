class Navbar(Component):
    def render(self):
        return nav(
            a("Home", to="/"),
            a("Account", to="/account"),
            a("Form", to="/form"),
        )