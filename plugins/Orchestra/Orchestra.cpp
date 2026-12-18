// SPDX-License-Identifier: AGPL-3.0-only
// Concorde Orchestra. The unmodified SoundFont is an external data file.
#include <juce_audio_processors/juce_audio_processors.h>
#if JUCE_WINDOWS
 #include <windows.h>
#else
 #include <dlfcn.h>
#endif
#define TSF_IMPLEMENTATION
#define TSF_NO_STDIO
#include "tsf.h"

static juce::File soundBank() {
    static int location;
    juce::String module;
   #if JUCE_WINDOWS
    HMODULE instance = nullptr;
    if (!GetModuleHandleExW(GET_MODULE_HANDLE_EX_FLAG_FROM_ADDRESS | GET_MODULE_HANDLE_EX_FLAG_UNCHANGED_REFCOUNT,
                            reinterpret_cast<LPCWSTR>(&location), &instance)) return {};
    wchar_t path[32768] = {};
    if (!GetModuleFileNameW(instance, path, 32768)) return {};
    module = path;
   #else
    Dl_info info{};
    if (!dladdr(&location, &info)) return {};
    module = juce::String::fromUTF8(info.dli_fname);
   #endif
    return juce::File(module).getParentDirectory().getParentDirectory()
              .getChildFile("Resources").getChildFile("TimGM6mb.sf2");
}

class Orchestra final : public juce::AudioProcessor {
    std::unique_ptr<tsf, decltype(&tsf_close)> bank{nullptr, &tsf_close};
    juce::AudioParameterChoice* instrument = nullptr;
    std::array<float, 1024> temp{};
    int last = -1;
public:
    Orchestra() : AudioProcessor(BusesProperties().withOutput("Output", juce::AudioChannelSet::stereo(), true)) {
        juce::MemoryBlock bytes;
        auto file = soundBank();
        if (file.getSize() > 0 && file.getSize() < 32000000 && file.loadFileAsData(bytes))
            bank.reset(tsf_load_memory(bytes.getData(), static_cast<int>(bytes.getSize())));
        juce::StringArray names;
        for (int i=0; i<=128; ++i) {
            auto name = bank ? tsf_bank_get_presetname(bank.get(), i==128 ? 128 : 0, i==128 ? 48 : i) : nullptr;
            names.add(juce::String(i) + " " + (name ? juce::String::fromUTF8(name) : "Unavailable"));
        }
        addParameter(instrument = new juce::AudioParameterChoice(juce::ParameterID{"instrument",1},"Instrument",names,40));
    }
    const juce::String getName() const override { return "Concorde Orchestra"; }
    bool acceptsMidi() const override { return true; }
    bool producesMidi() const override { return false; }
    bool isMidiEffect() const override { return false; }
    double getTailLengthSeconds() const override { return 3.0; }
    int getNumPrograms() override { return 1; }
    int getCurrentProgram() override { return 0; }
    void setCurrentProgram(int) override {}
    const juce::String getProgramName(int) override { return "Orchestra"; }
    void changeProgramName(int,const juce::String&) override {}
    bool hasEditor() const override { return true; }
    juce::AudioProcessorEditor* createEditor() override { return new juce::GenericAudioProcessorEditor(*this); }
    void getStateInformation(juce::MemoryBlock& data) override {
        juce::MemoryOutputStream out(data,false);
        out.writeInt(instrument->getIndex());
    }
    void setStateInformation(const void* data,int bytes) override {
        if(bytes!=4)return;
        juce::MemoryInputStream in(data,4,false);
        *instrument=juce::jlimit(0,128,in.readInt());
    }
    void prepareToPlay(double rate,int) override {
        if (!bank) return;
        tsf_reset(bank.get());
        tsf_set_output(bank.get(),TSF_STEREO_INTERLEAVED,static_cast<int>(rate),-2.0f);
        tsf_set_max_voices(bank.get(),96);
        tsf_channel_set_presetindex(bank.get(),0,0);
        last=-1;
    }
    void releaseResources() override { if(bank) tsf_reset(bank.get()); }
    void reset() override { if(bank) tsf_channel_sounds_off_all(bank.get(),0); }
    bool isBusesLayoutSupported(const BusesLayout& b) const override {
        return b.getMainOutputChannelSet()==juce::AudioChannelSet::stereo();
    }
    void processBlock(juce::AudioBuffer<float>& out,juce::MidiBuffer& events) override {
        juce::ScopedNoDenormals guard;
        out.clear();
        if (!bank || out.getNumChannels()<2) return;
        auto* f=bank.get();
        const int patch=instrument->getIndex();
        if (patch!=last) {
            tsf_channel_sounds_off_all(f,0);
            if (!tsf_channel_set_bank_preset(f,0,patch==128?128:0,patch==128?48:patch)) return;
            last=patch;
        }
        int position=0;
        auto render=[&](int end) {
            while(position<end) {
                const int n=std::min(end-position,512);
                tsf_render_float(f,temp.data(),n,0);
                for(int c=0;c<2;++c) {
                    float* dst=out.getWritePointer(c,position);
                    for(int j=0;j<n;++j) dst[j]=temp[2*j+c];
                }
                position+=n;
            }
        };
        for(auto meta:events) {
            render(juce::jlimit(0,out.getNumSamples(),meta.samplePosition));
            if (meta.numBytes!=3) continue;
            const auto msg=meta.getMessage();
            if(msg.isNoteOn()) tsf_channel_note_on(f,0,msg.getNoteNumber(),msg.getFloatVelocity());
            else if(msg.isNoteOff()) tsf_channel_note_off(f,0,msg.getNoteNumber());
            else if(msg.isController()) tsf_channel_midi_control(f,0,msg.getControllerNumber(),msg.getControllerValue());
            else if(msg.isPitchWheel()) tsf_channel_set_pitchwheel(f,0,msg.getPitchWheelValue());
        }
        render(out.getNumSamples());
        events.clear();
    }
};
juce::AudioProcessor* JUCE_CALLTYPE createPluginFilter() { return new Orchestra(); }
