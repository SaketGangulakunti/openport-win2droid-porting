// compatibility_scorer.cpp

#include <windows.h>
#include <string>
#include <vector>

extern "C"
{

__declspec(dllexport)
int CalculateCompatibility(const char* imports)
{
    int score = 100;

    std::string data(imports);

    struct Rule
    {
        const char* module;
        int penalty;
    };

    std::vector<Rule> rules =
    {
        {"d3d12.dll", 35},
        {"d3d11.dll", 15},
        {"dxgi.dll", 10},
        {"dwmapi.dll", 5},
        {"user32.dll", 3},

        {"kernel32.dll", 0},

        {"UnityPlayer.dll", 20},
        {"mono-2.0", 10},
        {"ucrtbase.dll", 1},

        {"Qt6Core.dll", 5},
        {"Qt5Core.dll", 8},

        {"python312.dll", -10},
        {"python311.dll", -10},

        {"electron.exe", -15}
    };

    for (const auto& rule : rules)
    {
        if (data.find(rule.module) != std::string::npos)
        {
            score -= rule.penalty;
        }
    }

    if (score > 100)
        score = 100;

    if (score < 0)
        score = 0;

    return score;
}

}
