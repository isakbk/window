"""import apks_pytoon.everywhere  ->  this app is built for every platform."""
from ._targets import add

add("android", "mac", "windows", "linux", "web", "ios")
