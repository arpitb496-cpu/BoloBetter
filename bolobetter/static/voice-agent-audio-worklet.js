// Local microphone only. The page forwards frames only after explicit consent and a genuine upstream connected event.
class VoiceQAInput extends AudioWorkletProcessor {
  constructor() {
    super();
    this.frame = new Int16Array(320); // 20 ms at the verified 16 kHz AudioContext sample rate
    this.pos = 0;
  }
  process(inputs) {
    const channel = inputs[0]?.[0];
    if (!channel) return true;
    for (let i = 0; i < channel.length; i++) {
      const n = Math.max(-1, Math.min(1, channel[i]));
      this.frame[this.pos++] = n < 0 ? n * 32768 : n * 32767;
      if (this.pos === this.frame.length) {
        const buffer = new ArrayBuffer(this.frame.length * 2);
        const data = new DataView(buffer);
        for (let j = 0; j < this.frame.length; j++) data.setInt16(j * 2, this.frame[j], true);
        this.port.postMessage(buffer, [buffer]);
        this.pos = 0;
      }
    }
    return true;
  }
}
registerProcessor("voice-qa-input", VoiceQAInput);
