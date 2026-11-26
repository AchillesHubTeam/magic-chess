// Write a binpack training file from "FEN|MOVE|SCORE|PLY|RESULT" lines.
//
// The trainer (nnue-pytorch) reads binpack, and nothing in this repository
// produced it before. Rather than reimplement the format, this tool includes
// the format header that ships with the trainer and uses its writer, so a
// format change upstream is a compile error here instead of a corrupt file.
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <iostream>
#include <string>
#include <vector>

#include "binpack.h"

static std::vector<std::string> split(const std::string& line) {
    std::vector<std::string> parts;
    std::string              current;
    for (char c : line)
    {
        if (c == '|')
        {
            parts.push_back(current);
            current.clear();
        }
        else
            current.push_back(c);
    }
    parts.push_back(current);
    return parts;
}

int main(int argc, char** argv) {
    if (argc < 2)
    {
        std::fprintf(stderr, "usage: %s output.binpack < entries\n", argv[0]);
        return 1;
    }
    binpack::CompressedTrainingDataEntryWriter writer(argv[1],
                                                      std::ios_base::out
                                                        | std::ios_base::trunc);
    std::string                                 line;
    long long                                   written = 0;
    long long                                   skipped = 0;
    while (std::getline(std::cin, line))
    {
        if (line.empty())
            continue;
        const auto parts = split(line);
        if (parts.size() != 5)
        {
            ++skipped;
            continue;
        }
        try
        {
            binpack::TrainingDataEntry entry;
            entry.pos    = chess::Position::fromFen(parts[0]);
            entry.move   = chess::uci::uciToMove(entry.pos, parts[1]);
            entry.score  = static_cast<std::int16_t>(std::atoi(parts[2].c_str()));
            entry.ply    = static_cast<std::uint16_t>(std::atoi(parts[3].c_str()));
            entry.result = static_cast<std::int16_t>(std::atoi(parts[4].c_str()));
            writer.addTrainingDataEntry(entry);
            ++written;
        }
        catch (...)
        {
            ++skipped;
        }
    }
    std::fprintf(stderr, "entries written: %lld, skipped: %lld\n", written, skipped);
    return written > 0 ? 0 : 2;
}