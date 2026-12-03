"""Fixed-width hardware register storage shared by emulator components."""


class UnsignedRegister:
    """Mask writes to hardware storage; reads and arithmetic use plain ints.

    Do not use for ALU temporaries, bank offsets or software clock counters:
    those must retain carry bits, large ROM offsets or elapsed time.
    """

    def __init__(self, bits):
        if bits < 1:
            raise ValueError("Register width must be positive")
        self.mask = (1 << bits) - 1

    def __set_name__(self, owner, name):
        self.storage_name = "_register_" + name

    def __get__(self, instance, owner=None):
        if instance is None:
            return self
        return instance.__dict__[self.storage_name]

    def __set__(self, instance, value):
        instance.__dict__[self.storage_name] = value & self.mask
