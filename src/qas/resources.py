"""Sample process RSS without instrumenting each Python allocation."""

import threading

import psutil


def sync_cuda(device="cpu"):
    if not str(device).startswith("cuda"):
        return
    import torch

    if torch.cuda.is_available():
        torch.cuda.synchronize(device)


class MemorySampler:
    def __init__(self, cuda=False):
        self.cuda = cuda
        self.cuda_peak_allocated = None
        self.cuda_peak_reserved = None

    def __enter__(self):
        self.process = psutil.Process()
        self.start = self.peak = self.process.memory_info().rss
        if self.cuda:
            import torch

            if torch.cuda.is_available():
                torch.cuda.synchronize()
                torch.cuda.reset_peak_memory_stats()
        self.stop = threading.Event()

        def sample():
            while not self.stop.wait(0.01):
                self.peak = max(self.peak, self.process.memory_info().rss)

        self.thread = threading.Thread(target=sample, daemon=True)
        self.thread.start()
        return self

    def __exit__(self, *args):
        if self.cuda:
            import torch

            if torch.cuda.is_available():
                torch.cuda.synchronize()
                self.cuda_peak_allocated = int(torch.cuda.max_memory_allocated())
                self.cuda_peak_reserved = int(torch.cuda.max_memory_reserved())
        self.peak = max(self.peak, self.process.memory_info().rss)
        self.stop.set()
        self.thread.join()
