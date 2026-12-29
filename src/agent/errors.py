class InfluencerError(Exception):
    """Dasar semua error yang dikenali sistem.

    rejected=True: platform TEGAS menolak langkah publikasi, jadi pasti belum terbit.
    """
    rejected = False


class KillSwitchActive(InfluencerError):
    pass


class BudgetExceeded(InfluencerError):
    """Anggaran tidak cukup: tunda, jangan coba ulang."""


class ProviderError(InfluencerError):
    """retryable=True hanya bila aman diulang (tidak ada efek samping yang mungkin sudah terjadi)."""

    def __init__(self, message: str, retryable: bool = False):
        super().__init__(message)
        self.retryable = retryable


class OutcomeUnknown(ProviderError):
    """Permintaan mungkin sudah diproses. DILARANG mengulang otomatis."""


class QualityRejected(InfluencerError):
    pass


class NotConfigured(InfluencerError):
    pass
