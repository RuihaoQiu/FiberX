def modbus_rtu_crc(hex_values):
    """
    Calculate Modbus RTU CRC for a list of hexadecimal string values.

    Args:
        hex_values (list): A list of hexadecimal strings.

    Returns:
        str: The CRC as a two-byte hexadecimal string in uppercase.
    """
    # Convert the hexadecimal string list to a byte array
    byte_data = bytearray(int(value, 16) for value in hex_values)

    # Initialize CRC variables
    crc = 0xFFFF
    for byte in byte_data:
        crc ^= byte
        for _ in range(8):
            if crc & 0x0001:
                crc = (crc >> 1) ^ 0xA001
            else:
                crc >>= 1

    # Format the CRC as a hexadecimal string
    # CRC low byte first, followed by high byte in Modbus RTU
    hex_string = " ".join(hex_values)
    crc_low = crc & 0xFF
    crc_high = (crc >> 8) & 0xFF

    return f"{hex_string} {crc_low:02X} {crc_high:02X}"


# print(modbus_rtu_crc("3A 10 00 F2 00 02 04 D8 F0 FF FF".split()))
