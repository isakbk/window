def layout(content, s):
    return div(
        header("My App"),
        Navbar(),
        content,
        footer("Made with apks_pytoon"),
    )