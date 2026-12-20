"""One-shot private HTTP worker; invoked only for cancellable API requests."""
import json
import sys
from .api import request_json

def main():
    try:
        arguments = json.loads(sys.stdin.read())
        result = {'payload': request_json(**arguments)}
    except Exception as error:
        result = {'error': str(error)}
    sys.stdout.write(json.dumps(result, ensure_ascii=True))

if __name__ == '__main__':
    main()
