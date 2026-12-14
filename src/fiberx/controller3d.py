import binascii
import time

import serial


class Controller3d:
    def __init__(self, port="COM8", baudrate=9600):  # COM8
        self.io = None
        try:
            self.io = serial.Serial(port=port, baudrate=baudrate, timeout=0.1)
        except serial.serialutil.SerialException:
            print(f"Could not open port {port}")

        self.factor_mm = 800  # 1mm=800steps
        self.A1_xyz = (
            82,
            12,
            33,
        )  # A1 standby point, unit mm  (H to A, 1 to 12, high to low) (82, 5, 16)
        self.dz = 10  # from standby point to detection point, +10mm in z
        self.dxy = 9  # distance between nearest label, unit mm

    def send_data(self, data: str):
        if self.io is None:
            return
        code_string = "".join(data.split())
        data_bin = binascii.unhexlify(code_string)
        self.io.write(data_bin)

    @staticmethod
    def get_checksum(hex_str: str) -> str:
        """example:
        hex_str: 3A 01 00 00 00 00 00 00 00
        output: 3B
        """
        bytes_ = [int(x, 16) for x in hex_str.split()]
        return f"{(sum(bytes_) & 0xFF):02X}"

    @staticmethod
    def int2hex(num: int) -> str:
        """length: 8 bits"""
        if num < 0:
            num = (1 << 32) + num

        hex_str = format(num, "08X")
        return " ".join(hex_str[i : i + 2] for i in range(0, len(hex_str), 2))

    def get_code(self, hex_str_9: str) -> str:
        checksum = self.get_checksum(hex_str=hex_str_9)
        code = f"{hex_str_9} {checksum} 0D 0A"
        return code

    def move_to_x(self, x: float):
        n_steps = int(x * self.factor_mm)
        hex_str_4 = self.int2hex(n_steps)
        hex_str_9 = f"3A 06 00 00 00 {hex_str_4}"
        code = self.get_code(hex_str_9)
        self.send_data(data=code)
        time.sleep(0.1)

    def move_to_y(self, y: float):
        n_steps = int(y * self.factor_mm)
        hex_str_4 = self.int2hex(n_steps)
        hex_str_9 = f"3A 07 00 00 00 {hex_str_4}"
        code = self.get_code(hex_str_9)
        self.send_data(data=code)
        time.sleep(0.1)

    def move_to_z(self, z: float):
        n_steps = int(z * self.factor_mm)
        hex_str_4 = self.int2hex(n_steps)
        hex_str_9 = f"3A 08 00 00 00 {hex_str_4}"
        code = self.get_code(hex_str_9)
        self.send_data(data=code)
        time.sleep(0.1)

    def move_to(self, xyz: tuple):
        x, y, z = xyz
        self.move_to_x(x=x)
        self.move_to_y(y=y)
        self.move_to_z(z=z)

    def zero_xyz(self):
        self.move_to(xyz=(0, 0, 0))

    def move_to_start_point(self):
        self.zero_xyz()

    def get_xyz(self, label: str) -> tuple:
        """TODO: put constrains on label"""
        a, b = label[0], label[1:]
        n_x = int(a, 20) - int("a", 20)
        n_y = int(b) - 1
        ax, ay, az = self.A1_xyz
        x = ax - n_x * self.dxy
        y = ay + n_y * self.dxy
        z = az
        return (x, y, z)

    def move_to_standby_point(self, label: str):
        xyz = self.get_xyz(label=label)
        self.move_to(xyz=xyz)

    def start_detect(self, label: str):
        x, y, z = self.get_xyz(label=label)
        xyz_in = (x, y, z + self.dz)
        self.move_to(xyz=xyz_in)

    def finish_detect(self, label: str):
        xyz = self.get_xyz(label=label)
        self.move_to(xyz=xyz)

    # def detect_z(self, label: str, t: float):
    #     self.start_detect(label)
    #     time.sleep(t)
    #     self.finish_detect(label)

    # def detect(self, label: str, t: float, move_t: float=2):
    #     self.move_to_standby_point(label=label)
    #     time.sleep(move_t)
    #     self.detect_z(label=label, t=t)

    # def start_flow(self, path: list):
    #     self.detect(label=path[0][0], t=path[0][1], move_t=5)
    #     for label, t in path[1:]:
    #         self.detect(label=label, t=t)
    #     time.sleep(1)


if __name__ == "__main__":
    controller = Controller3d()
    # controller.detect(label="A1", t=5, move_t=5)
    controller.move_to_standby_point("A1")
    # controller.move_to_standby_point(path = [("A1", 5), ("G2", 5)])
