from . import create_app

PORT = 8002


def run():
    create_app().run(host='127.0.0.1', port=PORT, debug=False)


if __name__ == '__main__':
    run()
