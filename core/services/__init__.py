# core/services/__init__.py
from core.services.observability_service import ObservabilityService

try:
    from core.services.suno_dsp_remediation import (
        apply_vocal_vad_gate,
        apply_envelope_slew_limiter,
        build_4act_suno_stream_varied,
        synthesize_dynamic_band4_air,
        extract_and_restore_sfx,
    )
except ImportError:
    apply_vocal_vad_gate = None
    apply_envelope_slew_limiter = None
    build_4act_suno_stream_varied = None
    synthesize_dynamic_band4_air = None
    extract_and_restore_sfx = None

__all__ = [
    "ObservabilityService",
    "apply_vocal_vad_gate",
    "apply_envelope_slew_limiter",
    "build_4act_suno_stream_varied",
    "synthesize_dynamic_band4_air",
    "extract_and_restore_sfx",
]

