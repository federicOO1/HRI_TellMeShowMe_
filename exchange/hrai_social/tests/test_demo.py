from hrai_social.demo import Demo


def test_demo_runs_and_tells_the_story():
    lines: list[str] = []
    Demo(out=lines.append).run()
    text = "\n".join(lines)
    assert "Thank you, I didn't know the blue mug was hot." in text
    assert "by the handle, as you like." in text
    assert "Picking up the bowl." in text
    assert "you are a child" in text
    assert "I'm not sure who is speaking" in text
    assert "her usual mug, from history: blue_mug" in text
    assert "I've learned Nonna's tea" in text
    assert "16:00" in text
    assert "you may not change Nonna Rosa's routines" in text
    assert "Shall I bring Nonna the almonds instead?" in text
    assert "negotiation: nothing left to offer" in text
