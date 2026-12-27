"""Keep default pytest runs off physical OpenCV hardware and live MySQL."""
from contextlib import ExitStack
import os
from unittest.mock import patch


def pytest_configure(config):
    import cv2
    import pymysql

    guards = ExitStack()
    config.add_cleanup(guards.close)
    guards.enter_context(patch.dict(os.environ, PL_DB_USER="", PL_DB_PASSWORD="", PL_DB_SSL_CA=""))
    guards.enter_context(patch.object(
        pymysql, "connect", side_effect=AssertionError("Mock MySQL in automated tests")))
    for name in ("VideoCapture", "namedWindow", "imshow", "waitKey", "waitKeyEx",
                 "getWindowProperty", "resizeWindow", "destroyWindow", "destroyAllWindows"):
        guards.enter_context(patch.object(
            cv2, name, side_effect=AssertionError(f"Mock cv2.{name} in automated tests")))
