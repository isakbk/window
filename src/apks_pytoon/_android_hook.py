"""python-for-android hook (copied to build/android/p4a_hook.py): lets <input type="file"> open the file picker."""
import os

FIELD = "\n    static android.webkit.ValueCallback<android.net.Uri[]> apksFiles;\n"

CHROME = '''mWebView.setWebChromeClient(new android.webkit.WebChromeClient() {
                @Override
                public boolean onShowFileChooser(WebView view, android.webkit.ValueCallback<Uri[]> callback,
                        FileChooserParams params) {
                    if (PythonActivity.apksFiles != null) PythonActivity.apksFiles.onReceiveValue(null);
                    PythonActivity.apksFiles = callback;
                    try {
                        PythonActivity.mActivity.startActivityForResult(params.createIntent(), 4711);
                    } catch (Exception e) {
                        PythonActivity.apksFiles = null;
                        return false;
                    }
                    return true;
                }
            });
            '''

RESULT = '''
        if (requestCode == 4711) {
            if (apksFiles != null)
                apksFiles.onReceiveValue(android.webkit.WebChromeClient.FileChooserParams.parseResult(resultCode, intent));
            apksFiles = null;
            return;
        }'''

_CLASS = "public class PythonActivity extends Activity {"
_CLIENT = "mWebView.setWebViewClient("
_ON_RESULT = "protected void onActivityResult(int requestCode, int resultCode, Intent intent) {"


def patch(java):
    if "apksFiles" in java:
        return java
    for anchor in (_CLASS, _CLIENT, _ON_RESULT):
        if anchor not in java:
            raise SystemExit("apks hook: PythonActivity.java changed, cannot find: " + anchor)
    java = java.replace(_CLASS, _CLASS + FIELD, 1)
    java = java.replace(_CLIENT, CHROME + _CLIENT, 1)
    return java.replace(_ON_RESULT, _ON_RESULT + RESULT, 1)


def before_apk_assemble(toolchain):
    try:
        _apply(toolchain)
    except (Exception, SystemExit) as error:
        print("WARNING: apks file picker not added:", error)


def _apply(toolchain):
    path = os.path.join(toolchain._dist.dist_dir, "src", "main", "java", "org", "kivy", "android", "PythonActivity.java")
    with open(path, encoding="utf-8") as f:
        java = f.read()
    with open(path, "w", encoding="utf-8") as f:
        f.write(patch(java))
