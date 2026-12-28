from src.streeteasymonitor.config import Config
from src.streeteasymonitor.monitor import Monitor


def main(**kwargs):
    with Monitor(**kwargs) as monitor:
        monitor.run()


if __name__ == '__main__':
    main(**Config.defaults)
