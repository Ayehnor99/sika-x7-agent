"""UI checks replacing the removed Benjamin/Sniper engine regression suite (Phase 1A)."""
from __future__ import annotations

from tests.ui_source import html_text, ui_source_text


def test_benjamin_card_replaced_by_shared_media_card():
    html = ui_source_text()

    # The old Benjamin display / engine hooks are removed; the shared btc_lord
    # media card replaces the reserved card shell.
    for legacy_ui in (
        "Six checks required on a closed bar (8-bar cooldown per side)",
        "A+ fires on closed candles only; the checks row previews the forming bar",
        "SMC Disc+Demand",
        "SMC Prem+Supply",
        "benjamin$",
        "A+ Long",
        "A+ Short",
        "Scan All TFs",
        "ben-top",
        "ben-rules",
        "ben-chk",
        "ben-mtf",
        "bBenScan",
        "benChk",
        "benMtf",
        "benNow",
        "renderBenjaminUI",
        "scanBenjaminMTF",
        "maybeNotifyBenjamin",
        "evalBenjamin",
        "legacySniperV7",
        "SIKA_LEGACY_SNIPER_V7",
    ):
        assert legacy_ui not in html, legacy_ui
    assert '<div class="ben-bar mono" id="benBar" data-media-mode="flag" data-mood="groove" aria-label="btc_lord media card">' in html
    assert 'id="benFlagCv"' in html and 'id="benBotImg"' in html
    assert 'id="benBotAnchor"' in html and 'id="benGear"' in html and 'id="benPop"' in html
    assert 'id="benVidPane"' in html and 'id="benMusPane"' in html
    assert "globalThis.SikaBenCard" in html
    assert '<script type="module" src="/assets/app.js"></script>' in html


def test_timeframes_and_indicator_controls_moved_into_smc_card():
    html = html_text()
    source = ui_source_text()
    smc_markup = html[html.index('<div class="smc-bar mono" id="smcBar">') : html.index('<div class="ben-bar mono" id="benBar"')]
    for control in ('id="tfbar"', 'id="tfs"', 'id="tType"', 'id="tVol"', 'id="tMacd"', 'id="tRsi"', 'id="bEmaSheet"', 'id="tBoll"', 'id="tVwap"'):
        assert control in smc_markup, control

    dock_markup = html[html.index('<div class="dock">') : html.index('</div>', html.index('<div class="dock">'))]
    for control in ('id="tRisk"', 'id="tSmc"', 'id="bCol"', 'id="bTheme"', 'id="bWarm"'):
        assert control in dock_markup, control
    for moved in ('id="tVol"', 'id="tMacd"', 'id="tRsi"', 'id="bEmaSheet"', 'id="tBoll"', 'id="tVwap"'):
        assert moved not in dock_markup, moved

    # SMC card carries the controls, so it opens on load regardless of stored state.
    assert "S.smc = true;" in source
    assert "S.benjamin = true;" in source
    assert "benjamin: true, smc: true" in source
