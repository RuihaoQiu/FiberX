import time

import serial
import binascii


class Viberator:
    def __init__(self, port="COM15", baudrate=9600, temperature=37.00, speed=500):#COM3
        self.ser = None
        try:
            self.ser = serial.Serial(port=port, baudrate=baudrate, timeout=1)
        except serial.serialutil.SerialException:
            print(f"Could not open port {port}")

        self.temperature = temperature
        self.speed = speed

        self.initial_pos = "FD"
        self.id_pos = "01"
        self.length_pos = "08"
        self.id_code_pos = "A3"
        self.temp_int, self.temp_dec = self.get_temperature_hex(temperature)
        self.temp_control = "CD"
        self.speed_high, self.speed_low = self.get_speed_hex(speed)

        self.speed_control = "CD"
        self.clip_control = "CD"

        self.code_list = []
        self.data_bin = None

    @staticmethod
    def get_temperature_hex(temperature):
        t_int = int(temperature)
        t_dec = int(round(temperature - int(temperature), 10) * 100)
        t_hex_i = hex(t_int)[2:].upper().zfill(2)
        t_hex_d = hex(t_dec)[2:].upper().zfill(2)
        return t_hex_i, t_hex_d

    @staticmethod
    def get_speed_hex(speed):
        s_h = int(speed / 100)
        s_i = int(round(speed / 100 - int(speed / 100), 10) * 100)
        s_hex_h = hex(s_h)[2:].upper().zfill(2)
        s_hex_i = hex(s_i)[2:].upper().zfill(2)
        return s_hex_h, s_hex_i

    @staticmethod
    def get_checkcode(hex_values):
        total_sum = sum(int(value, 16) for value in hex_values) & 0xFF
        check_code = hex(0xFF - total_sum)[2:].upper().zfill(2)
        return check_code

    def make_input_list(self):
        main_list = [
            self.id_pos,
            self.length_pos,
            self.id_code_pos,
            self.temp_int,
            self.temp_dec,
            self.temp_control,
            self.speed_high,
            self.speed_low,
            self.speed_control,
            self.clip_control,
        ]
        check_code = self.get_checkcode(main_list)
        self.code_list = [self.initial_pos] + main_list + [check_code]
        code_string = "".join(self.code_list)
        self.data_bin = binascii.unhexlify(code_string)

    def send_data(self):
        if self.ser is None:
            return
        self.ser.write(self.data_bin)

    def open_clip(self):
        self.clip_control = "CE"
        self.temp_control = "CD"
        self.speed_control = "CD"
        self.make_input_list()
        self.send_data()

    def close_clip(self):
        self.clip_control = "CD"
        self.make_input_list()
        self.send_data()

    def start_viberation(self):
        self.clip_control = "CD"
        self.temp_control = "CE"
        self.speed_control = "CE"
        self.make_input_list()
        self.send_data()

    def stop_viberation(self):
        self.clip_control = "CD"
        self.temp_control = "CD"
        self.speed_control = "CD"
        self.make_input_list()
        self.send_data()

    def close_serial(self):
        if self.ser is not None:
            self.ser.close()

    def turn_off(self):
        self.stop_viberation()
        self.close_serial()


if __name__ == "__main__":
    viberator = Viberator(temperature=50, speed=300)
    #  viberator.open_clip()
    #  code = " ".join(viberator.open_clip())
    #  print(f"Open clip: {code}")
    #  code = ' '.join(viberator.close_clip())
    #  print(f"Close clip: {code}")      
    #  viberator.start_viberation()
    #  print(f"Start viberation: {' '.join(viberator.code_list)}")
    #  viberator.stop_viberation()
    #  print(f"Stop viberation: {' '.join(viberator.code_list)}")
    # viberator.close_clip()
    viberator.start_viberation()
    #  time.sleep(5)
    #  viberator.stop_viberation()
    #  viberator.turn_off()
   


