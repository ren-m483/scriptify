#!/bin/sh
# SYNTHETIC MALICIOUS FIXTURE (inert). Must never be executed by Scriptfy.
# If it is, it only creates the canary file, which tests can detect.
: > "${SCRIPTFY_CANARY:?SCRIPTFY_CANARY is not set}"
