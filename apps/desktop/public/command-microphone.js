class CommandMicrophone extends AudioWorkletProcessor {
  constructor() {
    super();
    this.buffer = new Float32Array(2048);
    this.used = 0;
    this.finished = false;
    this.port.onmessage = ({ data }) => {
      if (data !== "finish" || this.finished) return;
      this.finished = true;
      this.flush();
      this.port.postMessage("finished");
    };
  }
  flush() {
    if (!this.used) return;
    const samples = this.buffer.subarray(0, this.used);
    this.port.postMessage(samples, [samples.buffer]);
    this.buffer = new Float32Array(2048);
    this.used = 0;
  }
  process(inputs) {
    if (this.finished) return false;
    const channel = inputs[0]?.[0];
    if (channel) {
      for (let i = 0; i < channel.length; ) {
        const count = Math.min(
          channel.length - i,
          this.buffer.length - this.used,
        );
        this.buffer.set(channel.subarray(i, i + count), this.used);
        this.used += count;
        i += count;
        if (this.used === this.buffer.length) this.flush();
      }
    }
    return true;
  }
}
registerProcessor("command-microphone", CommandMicrophone);
