// pcu_dispatcher — Global Task Dispatcher
// 256 PCU slots, round-robin / priority / affinity
`timescale 1ns/1ps

module pcu_dispatcher (
  input  wire                       clk,
  input  wire                       rst_n,
  input  wire                       task_valid_in,
  input  wire [4:0]    task_opcode,
  input  wire [15:0]  task_operand_a,
  input  wire [15:0]  task_operand_b,
  input  wire [7:0] task_target_pcu,
  output wire                       task_ready,
  output wire                       pcu000_start,
  output wire [4:0]    pcu000_opcode,
  output wire [15:0]  pcu000_operand_a,
  output wire [15:0]  pcu000_operand_b,
  output wire                       pcu001_start,
  output wire [4:0]    pcu001_opcode,
  output wire [15:0]  pcu001_operand_a,
  output wire [15:0]  pcu001_operand_b,
  output wire                       pcu002_start,
  output wire [4:0]    pcu002_opcode,
  output wire [15:0]  pcu002_operand_a,
  output wire [15:0]  pcu002_operand_b,
  output wire                       pcu003_start,
  output wire [4:0]    pcu003_opcode,
  output wire [15:0]  pcu003_operand_a,
  output wire [15:0]  pcu003_operand_b,
  output wire                       pcu004_start,
  output wire [4:0]    pcu004_opcode,
  output wire [15:0]  pcu004_operand_a,
  output wire [15:0]  pcu004_operand_b,
  output wire                       pcu005_start,
  output wire [4:0]    pcu005_opcode,
  output wire [15:0]  pcu005_operand_a,
  output wire [15:0]  pcu005_operand_b,
  output wire                       pcu006_start,
  output wire [4:0]    pcu006_opcode,
  output wire [15:0]  pcu006_operand_a,
  output wire [15:0]  pcu006_operand_b,
  output wire                       pcu007_start,
  output wire [4:0]    pcu007_opcode,
  output wire [15:0]  pcu007_operand_a,
  output wire [15:0]  pcu007_operand_b,
  output wire                       pcu008_start,
  output wire [4:0]    pcu008_opcode,
  output wire [15:0]  pcu008_operand_a,
  output wire [15:0]  pcu008_operand_b,
  output wire                       pcu009_start,
  output wire [4:0]    pcu009_opcode,
  output wire [15:0]  pcu009_operand_a,
  output wire [15:0]  pcu009_operand_b,
  output wire                       pcu010_start,
  output wire [4:0]    pcu010_opcode,
  output wire [15:0]  pcu010_operand_a,
  output wire [15:0]  pcu010_operand_b,
  output wire                       pcu011_start,
  output wire [4:0]    pcu011_opcode,
  output wire [15:0]  pcu011_operand_a,
  output wire [15:0]  pcu011_operand_b,
  output wire                       pcu012_start,
  output wire [4:0]    pcu012_opcode,
  output wire [15:0]  pcu012_operand_a,
  output wire [15:0]  pcu012_operand_b,
  output wire                       pcu013_start,
  output wire [4:0]    pcu013_opcode,
  output wire [15:0]  pcu013_operand_a,
  output wire [15:0]  pcu013_operand_b,
  output wire                       pcu014_start,
  output wire [4:0]    pcu014_opcode,
  output wire [15:0]  pcu014_operand_a,
  output wire [15:0]  pcu014_operand_b,
  output wire                       pcu015_start,
  output wire [4:0]    pcu015_opcode,
  output wire [15:0]  pcu015_operand_a,
  output wire [15:0]  pcu015_operand_b,
  output wire                       pcu016_start,
  output wire [4:0]    pcu016_opcode,
  output wire [15:0]  pcu016_operand_a,
  output wire [15:0]  pcu016_operand_b,
  output wire                       pcu017_start,
  output wire [4:0]    pcu017_opcode,
  output wire [15:0]  pcu017_operand_a,
  output wire [15:0]  pcu017_operand_b,
  output wire                       pcu018_start,
  output wire [4:0]    pcu018_opcode,
  output wire [15:0]  pcu018_operand_a,
  output wire [15:0]  pcu018_operand_b,
  output wire                       pcu019_start,
  output wire [4:0]    pcu019_opcode,
  output wire [15:0]  pcu019_operand_a,
  output wire [15:0]  pcu019_operand_b,
  output wire                       pcu020_start,
  output wire [4:0]    pcu020_opcode,
  output wire [15:0]  pcu020_operand_a,
  output wire [15:0]  pcu020_operand_b,
  output wire                       pcu021_start,
  output wire [4:0]    pcu021_opcode,
  output wire [15:0]  pcu021_operand_a,
  output wire [15:0]  pcu021_operand_b,
  output wire                       pcu022_start,
  output wire [4:0]    pcu022_opcode,
  output wire [15:0]  pcu022_operand_a,
  output wire [15:0]  pcu022_operand_b,
  output wire                       pcu023_start,
  output wire [4:0]    pcu023_opcode,
  output wire [15:0]  pcu023_operand_a,
  output wire [15:0]  pcu023_operand_b,
  output wire                       pcu024_start,
  output wire [4:0]    pcu024_opcode,
  output wire [15:0]  pcu024_operand_a,
  output wire [15:0]  pcu024_operand_b,
  output wire                       pcu025_start,
  output wire [4:0]    pcu025_opcode,
  output wire [15:0]  pcu025_operand_a,
  output wire [15:0]  pcu025_operand_b,
  output wire                       pcu026_start,
  output wire [4:0]    pcu026_opcode,
  output wire [15:0]  pcu026_operand_a,
  output wire [15:0]  pcu026_operand_b,
  output wire                       pcu027_start,
  output wire [4:0]    pcu027_opcode,
  output wire [15:0]  pcu027_operand_a,
  output wire [15:0]  pcu027_operand_b,
  output wire                       pcu028_start,
  output wire [4:0]    pcu028_opcode,
  output wire [15:0]  pcu028_operand_a,
  output wire [15:0]  pcu028_operand_b,
  output wire                       pcu029_start,
  output wire [4:0]    pcu029_opcode,
  output wire [15:0]  pcu029_operand_a,
  output wire [15:0]  pcu029_operand_b,
  output wire                       pcu030_start,
  output wire [4:0]    pcu030_opcode,
  output wire [15:0]  pcu030_operand_a,
  output wire [15:0]  pcu030_operand_b,
  output wire                       pcu031_start,
  output wire [4:0]    pcu031_opcode,
  output wire [15:0]  pcu031_operand_a,
  output wire [15:0]  pcu031_operand_b,
  output wire                       pcu032_start,
  output wire [4:0]    pcu032_opcode,
  output wire [15:0]  pcu032_operand_a,
  output wire [15:0]  pcu032_operand_b,
  output wire                       pcu033_start,
  output wire [4:0]    pcu033_opcode,
  output wire [15:0]  pcu033_operand_a,
  output wire [15:0]  pcu033_operand_b,
  output wire                       pcu034_start,
  output wire [4:0]    pcu034_opcode,
  output wire [15:0]  pcu034_operand_a,
  output wire [15:0]  pcu034_operand_b,
  output wire                       pcu035_start,
  output wire [4:0]    pcu035_opcode,
  output wire [15:0]  pcu035_operand_a,
  output wire [15:0]  pcu035_operand_b,
  output wire                       pcu036_start,
  output wire [4:0]    pcu036_opcode,
  output wire [15:0]  pcu036_operand_a,
  output wire [15:0]  pcu036_operand_b,
  output wire                       pcu037_start,
  output wire [4:0]    pcu037_opcode,
  output wire [15:0]  pcu037_operand_a,
  output wire [15:0]  pcu037_operand_b,
  output wire                       pcu038_start,
  output wire [4:0]    pcu038_opcode,
  output wire [15:0]  pcu038_operand_a,
  output wire [15:0]  pcu038_operand_b,
  output wire                       pcu039_start,
  output wire [4:0]    pcu039_opcode,
  output wire [15:0]  pcu039_operand_a,
  output wire [15:0]  pcu039_operand_b,
  output wire                       pcu040_start,
  output wire [4:0]    pcu040_opcode,
  output wire [15:0]  pcu040_operand_a,
  output wire [15:0]  pcu040_operand_b,
  output wire                       pcu041_start,
  output wire [4:0]    pcu041_opcode,
  output wire [15:0]  pcu041_operand_a,
  output wire [15:0]  pcu041_operand_b,
  output wire                       pcu042_start,
  output wire [4:0]    pcu042_opcode,
  output wire [15:0]  pcu042_operand_a,
  output wire [15:0]  pcu042_operand_b,
  output wire                       pcu043_start,
  output wire [4:0]    pcu043_opcode,
  output wire [15:0]  pcu043_operand_a,
  output wire [15:0]  pcu043_operand_b,
  output wire                       pcu044_start,
  output wire [4:0]    pcu044_opcode,
  output wire [15:0]  pcu044_operand_a,
  output wire [15:0]  pcu044_operand_b,
  output wire                       pcu045_start,
  output wire [4:0]    pcu045_opcode,
  output wire [15:0]  pcu045_operand_a,
  output wire [15:0]  pcu045_operand_b,
  output wire                       pcu046_start,
  output wire [4:0]    pcu046_opcode,
  output wire [15:0]  pcu046_operand_a,
  output wire [15:0]  pcu046_operand_b,
  output wire                       pcu047_start,
  output wire [4:0]    pcu047_opcode,
  output wire [15:0]  pcu047_operand_a,
  output wire [15:0]  pcu047_operand_b,
  output wire                       pcu048_start,
  output wire [4:0]    pcu048_opcode,
  output wire [15:0]  pcu048_operand_a,
  output wire [15:0]  pcu048_operand_b,
  output wire                       pcu049_start,
  output wire [4:0]    pcu049_opcode,
  output wire [15:0]  pcu049_operand_a,
  output wire [15:0]  pcu049_operand_b,
  output wire                       pcu050_start,
  output wire [4:0]    pcu050_opcode,
  output wire [15:0]  pcu050_operand_a,
  output wire [15:0]  pcu050_operand_b,
  output wire                       pcu051_start,
  output wire [4:0]    pcu051_opcode,
  output wire [15:0]  pcu051_operand_a,
  output wire [15:0]  pcu051_operand_b,
  output wire                       pcu052_start,
  output wire [4:0]    pcu052_opcode,
  output wire [15:0]  pcu052_operand_a,
  output wire [15:0]  pcu052_operand_b,
  output wire                       pcu053_start,
  output wire [4:0]    pcu053_opcode,
  output wire [15:0]  pcu053_operand_a,
  output wire [15:0]  pcu053_operand_b,
  output wire                       pcu054_start,
  output wire [4:0]    pcu054_opcode,
  output wire [15:0]  pcu054_operand_a,
  output wire [15:0]  pcu054_operand_b,
  output wire                       pcu055_start,
  output wire [4:0]    pcu055_opcode,
  output wire [15:0]  pcu055_operand_a,
  output wire [15:0]  pcu055_operand_b,
  output wire                       pcu056_start,
  output wire [4:0]    pcu056_opcode,
  output wire [15:0]  pcu056_operand_a,
  output wire [15:0]  pcu056_operand_b,
  output wire                       pcu057_start,
  output wire [4:0]    pcu057_opcode,
  output wire [15:0]  pcu057_operand_a,
  output wire [15:0]  pcu057_operand_b,
  output wire                       pcu058_start,
  output wire [4:0]    pcu058_opcode,
  output wire [15:0]  pcu058_operand_a,
  output wire [15:0]  pcu058_operand_b,
  output wire                       pcu059_start,
  output wire [4:0]    pcu059_opcode,
  output wire [15:0]  pcu059_operand_a,
  output wire [15:0]  pcu059_operand_b,
  output wire                       pcu060_start,
  output wire [4:0]    pcu060_opcode,
  output wire [15:0]  pcu060_operand_a,
  output wire [15:0]  pcu060_operand_b,
  output wire                       pcu061_start,
  output wire [4:0]    pcu061_opcode,
  output wire [15:0]  pcu061_operand_a,
  output wire [15:0]  pcu061_operand_b,
  output wire                       pcu062_start,
  output wire [4:0]    pcu062_opcode,
  output wire [15:0]  pcu062_operand_a,
  output wire [15:0]  pcu062_operand_b,
  output wire                       pcu063_start,
  output wire [4:0]    pcu063_opcode,
  output wire [15:0]  pcu063_operand_a,
  output wire [15:0]  pcu063_operand_b,
  output wire                       pcu064_start,
  output wire [4:0]    pcu064_opcode,
  output wire [15:0]  pcu064_operand_a,
  output wire [15:0]  pcu064_operand_b,
  output wire                       pcu065_start,
  output wire [4:0]    pcu065_opcode,
  output wire [15:0]  pcu065_operand_a,
  output wire [15:0]  pcu065_operand_b,
  output wire                       pcu066_start,
  output wire [4:0]    pcu066_opcode,
  output wire [15:0]  pcu066_operand_a,
  output wire [15:0]  pcu066_operand_b,
  output wire                       pcu067_start,
  output wire [4:0]    pcu067_opcode,
  output wire [15:0]  pcu067_operand_a,
  output wire [15:0]  pcu067_operand_b,
  output wire                       pcu068_start,
  output wire [4:0]    pcu068_opcode,
  output wire [15:0]  pcu068_operand_a,
  output wire [15:0]  pcu068_operand_b,
  output wire                       pcu069_start,
  output wire [4:0]    pcu069_opcode,
  output wire [15:0]  pcu069_operand_a,
  output wire [15:0]  pcu069_operand_b,
  output wire                       pcu070_start,
  output wire [4:0]    pcu070_opcode,
  output wire [15:0]  pcu070_operand_a,
  output wire [15:0]  pcu070_operand_b,
  output wire                       pcu071_start,
  output wire [4:0]    pcu071_opcode,
  output wire [15:0]  pcu071_operand_a,
  output wire [15:0]  pcu071_operand_b,
  output wire                       pcu072_start,
  output wire [4:0]    pcu072_opcode,
  output wire [15:0]  pcu072_operand_a,
  output wire [15:0]  pcu072_operand_b,
  output wire                       pcu073_start,
  output wire [4:0]    pcu073_opcode,
  output wire [15:0]  pcu073_operand_a,
  output wire [15:0]  pcu073_operand_b,
  output wire                       pcu074_start,
  output wire [4:0]    pcu074_opcode,
  output wire [15:0]  pcu074_operand_a,
  output wire [15:0]  pcu074_operand_b,
  output wire                       pcu075_start,
  output wire [4:0]    pcu075_opcode,
  output wire [15:0]  pcu075_operand_a,
  output wire [15:0]  pcu075_operand_b,
  output wire                       pcu076_start,
  output wire [4:0]    pcu076_opcode,
  output wire [15:0]  pcu076_operand_a,
  output wire [15:0]  pcu076_operand_b,
  output wire                       pcu077_start,
  output wire [4:0]    pcu077_opcode,
  output wire [15:0]  pcu077_operand_a,
  output wire [15:0]  pcu077_operand_b,
  output wire                       pcu078_start,
  output wire [4:0]    pcu078_opcode,
  output wire [15:0]  pcu078_operand_a,
  output wire [15:0]  pcu078_operand_b,
  output wire                       pcu079_start,
  output wire [4:0]    pcu079_opcode,
  output wire [15:0]  pcu079_operand_a,
  output wire [15:0]  pcu079_operand_b,
  output wire                       pcu080_start,
  output wire [4:0]    pcu080_opcode,
  output wire [15:0]  pcu080_operand_a,
  output wire [15:0]  pcu080_operand_b,
  output wire                       pcu081_start,
  output wire [4:0]    pcu081_opcode,
  output wire [15:0]  pcu081_operand_a,
  output wire [15:0]  pcu081_operand_b,
  output wire                       pcu082_start,
  output wire [4:0]    pcu082_opcode,
  output wire [15:0]  pcu082_operand_a,
  output wire [15:0]  pcu082_operand_b,
  output wire                       pcu083_start,
  output wire [4:0]    pcu083_opcode,
  output wire [15:0]  pcu083_operand_a,
  output wire [15:0]  pcu083_operand_b,
  output wire                       pcu084_start,
  output wire [4:0]    pcu084_opcode,
  output wire [15:0]  pcu084_operand_a,
  output wire [15:0]  pcu084_operand_b,
  output wire                       pcu085_start,
  output wire [4:0]    pcu085_opcode,
  output wire [15:0]  pcu085_operand_a,
  output wire [15:0]  pcu085_operand_b,
  output wire                       pcu086_start,
  output wire [4:0]    pcu086_opcode,
  output wire [15:0]  pcu086_operand_a,
  output wire [15:0]  pcu086_operand_b,
  output wire                       pcu087_start,
  output wire [4:0]    pcu087_opcode,
  output wire [15:0]  pcu087_operand_a,
  output wire [15:0]  pcu087_operand_b,
  output wire                       pcu088_start,
  output wire [4:0]    pcu088_opcode,
  output wire [15:0]  pcu088_operand_a,
  output wire [15:0]  pcu088_operand_b,
  output wire                       pcu089_start,
  output wire [4:0]    pcu089_opcode,
  output wire [15:0]  pcu089_operand_a,
  output wire [15:0]  pcu089_operand_b,
  output wire                       pcu090_start,
  output wire [4:0]    pcu090_opcode,
  output wire [15:0]  pcu090_operand_a,
  output wire [15:0]  pcu090_operand_b,
  output wire                       pcu091_start,
  output wire [4:0]    pcu091_opcode,
  output wire [15:0]  pcu091_operand_a,
  output wire [15:0]  pcu091_operand_b,
  output wire                       pcu092_start,
  output wire [4:0]    pcu092_opcode,
  output wire [15:0]  pcu092_operand_a,
  output wire [15:0]  pcu092_operand_b,
  output wire                       pcu093_start,
  output wire [4:0]    pcu093_opcode,
  output wire [15:0]  pcu093_operand_a,
  output wire [15:0]  pcu093_operand_b,
  output wire                       pcu094_start,
  output wire [4:0]    pcu094_opcode,
  output wire [15:0]  pcu094_operand_a,
  output wire [15:0]  pcu094_operand_b,
  output wire                       pcu095_start,
  output wire [4:0]    pcu095_opcode,
  output wire [15:0]  pcu095_operand_a,
  output wire [15:0]  pcu095_operand_b,
  output wire                       pcu096_start,
  output wire [4:0]    pcu096_opcode,
  output wire [15:0]  pcu096_operand_a,
  output wire [15:0]  pcu096_operand_b,
  output wire                       pcu097_start,
  output wire [4:0]    pcu097_opcode,
  output wire [15:0]  pcu097_operand_a,
  output wire [15:0]  pcu097_operand_b,
  output wire                       pcu098_start,
  output wire [4:0]    pcu098_opcode,
  output wire [15:0]  pcu098_operand_a,
  output wire [15:0]  pcu098_operand_b,
  output wire                       pcu099_start,
  output wire [4:0]    pcu099_opcode,
  output wire [15:0]  pcu099_operand_a,
  output wire [15:0]  pcu099_operand_b,
  output wire                       pcu100_start,
  output wire [4:0]    pcu100_opcode,
  output wire [15:0]  pcu100_operand_a,
  output wire [15:0]  pcu100_operand_b,
  output wire                       pcu101_start,
  output wire [4:0]    pcu101_opcode,
  output wire [15:0]  pcu101_operand_a,
  output wire [15:0]  pcu101_operand_b,
  output wire                       pcu102_start,
  output wire [4:0]    pcu102_opcode,
  output wire [15:0]  pcu102_operand_a,
  output wire [15:0]  pcu102_operand_b,
  output wire                       pcu103_start,
  output wire [4:0]    pcu103_opcode,
  output wire [15:0]  pcu103_operand_a,
  output wire [15:0]  pcu103_operand_b,
  output wire                       pcu104_start,
  output wire [4:0]    pcu104_opcode,
  output wire [15:0]  pcu104_operand_a,
  output wire [15:0]  pcu104_operand_b,
  output wire                       pcu105_start,
  output wire [4:0]    pcu105_opcode,
  output wire [15:0]  pcu105_operand_a,
  output wire [15:0]  pcu105_operand_b,
  output wire                       pcu106_start,
  output wire [4:0]    pcu106_opcode,
  output wire [15:0]  pcu106_operand_a,
  output wire [15:0]  pcu106_operand_b,
  output wire                       pcu107_start,
  output wire [4:0]    pcu107_opcode,
  output wire [15:0]  pcu107_operand_a,
  output wire [15:0]  pcu107_operand_b,
  output wire                       pcu108_start,
  output wire [4:0]    pcu108_opcode,
  output wire [15:0]  pcu108_operand_a,
  output wire [15:0]  pcu108_operand_b,
  output wire                       pcu109_start,
  output wire [4:0]    pcu109_opcode,
  output wire [15:0]  pcu109_operand_a,
  output wire [15:0]  pcu109_operand_b,
  output wire                       pcu110_start,
  output wire [4:0]    pcu110_opcode,
  output wire [15:0]  pcu110_operand_a,
  output wire [15:0]  pcu110_operand_b,
  output wire                       pcu111_start,
  output wire [4:0]    pcu111_opcode,
  output wire [15:0]  pcu111_operand_a,
  output wire [15:0]  pcu111_operand_b,
  output wire                       pcu112_start,
  output wire [4:0]    pcu112_opcode,
  output wire [15:0]  pcu112_operand_a,
  output wire [15:0]  pcu112_operand_b,
  output wire                       pcu113_start,
  output wire [4:0]    pcu113_opcode,
  output wire [15:0]  pcu113_operand_a,
  output wire [15:0]  pcu113_operand_b,
  output wire                       pcu114_start,
  output wire [4:0]    pcu114_opcode,
  output wire [15:0]  pcu114_operand_a,
  output wire [15:0]  pcu114_operand_b,
  output wire                       pcu115_start,
  output wire [4:0]    pcu115_opcode,
  output wire [15:0]  pcu115_operand_a,
  output wire [15:0]  pcu115_operand_b,
  output wire                       pcu116_start,
  output wire [4:0]    pcu116_opcode,
  output wire [15:0]  pcu116_operand_a,
  output wire [15:0]  pcu116_operand_b,
  output wire                       pcu117_start,
  output wire [4:0]    pcu117_opcode,
  output wire [15:0]  pcu117_operand_a,
  output wire [15:0]  pcu117_operand_b,
  output wire                       pcu118_start,
  output wire [4:0]    pcu118_opcode,
  output wire [15:0]  pcu118_operand_a,
  output wire [15:0]  pcu118_operand_b,
  output wire                       pcu119_start,
  output wire [4:0]    pcu119_opcode,
  output wire [15:0]  pcu119_operand_a,
  output wire [15:0]  pcu119_operand_b,
  output wire                       pcu120_start,
  output wire [4:0]    pcu120_opcode,
  output wire [15:0]  pcu120_operand_a,
  output wire [15:0]  pcu120_operand_b,
  output wire                       pcu121_start,
  output wire [4:0]    pcu121_opcode,
  output wire [15:0]  pcu121_operand_a,
  output wire [15:0]  pcu121_operand_b,
  output wire                       pcu122_start,
  output wire [4:0]    pcu122_opcode,
  output wire [15:0]  pcu122_operand_a,
  output wire [15:0]  pcu122_operand_b,
  output wire                       pcu123_start,
  output wire [4:0]    pcu123_opcode,
  output wire [15:0]  pcu123_operand_a,
  output wire [15:0]  pcu123_operand_b,
  output wire                       pcu124_start,
  output wire [4:0]    pcu124_opcode,
  output wire [15:0]  pcu124_operand_a,
  output wire [15:0]  pcu124_operand_b,
  output wire                       pcu125_start,
  output wire [4:0]    pcu125_opcode,
  output wire [15:0]  pcu125_operand_a,
  output wire [15:0]  pcu125_operand_b,
  output wire                       pcu126_start,
  output wire [4:0]    pcu126_opcode,
  output wire [15:0]  pcu126_operand_a,
  output wire [15:0]  pcu126_operand_b,
  output wire                       pcu127_start,
  output wire [4:0]    pcu127_opcode,
  output wire [15:0]  pcu127_operand_a,
  output wire [15:0]  pcu127_operand_b,
  output wire                       pcu128_start,
  output wire [4:0]    pcu128_opcode,
  output wire [15:0]  pcu128_operand_a,
  output wire [15:0]  pcu128_operand_b,
  output wire                       pcu129_start,
  output wire [4:0]    pcu129_opcode,
  output wire [15:0]  pcu129_operand_a,
  output wire [15:0]  pcu129_operand_b,
  output wire                       pcu130_start,
  output wire [4:0]    pcu130_opcode,
  output wire [15:0]  pcu130_operand_a,
  output wire [15:0]  pcu130_operand_b,
  output wire                       pcu131_start,
  output wire [4:0]    pcu131_opcode,
  output wire [15:0]  pcu131_operand_a,
  output wire [15:0]  pcu131_operand_b,
  output wire                       pcu132_start,
  output wire [4:0]    pcu132_opcode,
  output wire [15:0]  pcu132_operand_a,
  output wire [15:0]  pcu132_operand_b,
  output wire                       pcu133_start,
  output wire [4:0]    pcu133_opcode,
  output wire [15:0]  pcu133_operand_a,
  output wire [15:0]  pcu133_operand_b,
  output wire                       pcu134_start,
  output wire [4:0]    pcu134_opcode,
  output wire [15:0]  pcu134_operand_a,
  output wire [15:0]  pcu134_operand_b,
  output wire                       pcu135_start,
  output wire [4:0]    pcu135_opcode,
  output wire [15:0]  pcu135_operand_a,
  output wire [15:0]  pcu135_operand_b,
  output wire                       pcu136_start,
  output wire [4:0]    pcu136_opcode,
  output wire [15:0]  pcu136_operand_a,
  output wire [15:0]  pcu136_operand_b,
  output wire                       pcu137_start,
  output wire [4:0]    pcu137_opcode,
  output wire [15:0]  pcu137_operand_a,
  output wire [15:0]  pcu137_operand_b,
  output wire                       pcu138_start,
  output wire [4:0]    pcu138_opcode,
  output wire [15:0]  pcu138_operand_a,
  output wire [15:0]  pcu138_operand_b,
  output wire                       pcu139_start,
  output wire [4:0]    pcu139_opcode,
  output wire [15:0]  pcu139_operand_a,
  output wire [15:0]  pcu139_operand_b,
  output wire                       pcu140_start,
  output wire [4:0]    pcu140_opcode,
  output wire [15:0]  pcu140_operand_a,
  output wire [15:0]  pcu140_operand_b,
  output wire                       pcu141_start,
  output wire [4:0]    pcu141_opcode,
  output wire [15:0]  pcu141_operand_a,
  output wire [15:0]  pcu141_operand_b,
  output wire                       pcu142_start,
  output wire [4:0]    pcu142_opcode,
  output wire [15:0]  pcu142_operand_a,
  output wire [15:0]  pcu142_operand_b,
  output wire                       pcu143_start,
  output wire [4:0]    pcu143_opcode,
  output wire [15:0]  pcu143_operand_a,
  output wire [15:0]  pcu143_operand_b,
  output wire                       pcu144_start,
  output wire [4:0]    pcu144_opcode,
  output wire [15:0]  pcu144_operand_a,
  output wire [15:0]  pcu144_operand_b,
  output wire                       pcu145_start,
  output wire [4:0]    pcu145_opcode,
  output wire [15:0]  pcu145_operand_a,
  output wire [15:0]  pcu145_operand_b,
  output wire                       pcu146_start,
  output wire [4:0]    pcu146_opcode,
  output wire [15:0]  pcu146_operand_a,
  output wire [15:0]  pcu146_operand_b,
  output wire                       pcu147_start,
  output wire [4:0]    pcu147_opcode,
  output wire [15:0]  pcu147_operand_a,
  output wire [15:0]  pcu147_operand_b,
  output wire                       pcu148_start,
  output wire [4:0]    pcu148_opcode,
  output wire [15:0]  pcu148_operand_a,
  output wire [15:0]  pcu148_operand_b,
  output wire                       pcu149_start,
  output wire [4:0]    pcu149_opcode,
  output wire [15:0]  pcu149_operand_a,
  output wire [15:0]  pcu149_operand_b,
  output wire                       pcu150_start,
  output wire [4:0]    pcu150_opcode,
  output wire [15:0]  pcu150_operand_a,
  output wire [15:0]  pcu150_operand_b,
  output wire                       pcu151_start,
  output wire [4:0]    pcu151_opcode,
  output wire [15:0]  pcu151_operand_a,
  output wire [15:0]  pcu151_operand_b,
  output wire                       pcu152_start,
  output wire [4:0]    pcu152_opcode,
  output wire [15:0]  pcu152_operand_a,
  output wire [15:0]  pcu152_operand_b,
  output wire                       pcu153_start,
  output wire [4:0]    pcu153_opcode,
  output wire [15:0]  pcu153_operand_a,
  output wire [15:0]  pcu153_operand_b,
  output wire                       pcu154_start,
  output wire [4:0]    pcu154_opcode,
  output wire [15:0]  pcu154_operand_a,
  output wire [15:0]  pcu154_operand_b,
  output wire                       pcu155_start,
  output wire [4:0]    pcu155_opcode,
  output wire [15:0]  pcu155_operand_a,
  output wire [15:0]  pcu155_operand_b,
  output wire                       pcu156_start,
  output wire [4:0]    pcu156_opcode,
  output wire [15:0]  pcu156_operand_a,
  output wire [15:0]  pcu156_operand_b,
  output wire                       pcu157_start,
  output wire [4:0]    pcu157_opcode,
  output wire [15:0]  pcu157_operand_a,
  output wire [15:0]  pcu157_operand_b,
  output wire                       pcu158_start,
  output wire [4:0]    pcu158_opcode,
  output wire [15:0]  pcu158_operand_a,
  output wire [15:0]  pcu158_operand_b,
  output wire                       pcu159_start,
  output wire [4:0]    pcu159_opcode,
  output wire [15:0]  pcu159_operand_a,
  output wire [15:0]  pcu159_operand_b,
  output wire                       pcu160_start,
  output wire [4:0]    pcu160_opcode,
  output wire [15:0]  pcu160_operand_a,
  output wire [15:0]  pcu160_operand_b,
  output wire                       pcu161_start,
  output wire [4:0]    pcu161_opcode,
  output wire [15:0]  pcu161_operand_a,
  output wire [15:0]  pcu161_operand_b,
  output wire                       pcu162_start,
  output wire [4:0]    pcu162_opcode,
  output wire [15:0]  pcu162_operand_a,
  output wire [15:0]  pcu162_operand_b,
  output wire                       pcu163_start,
  output wire [4:0]    pcu163_opcode,
  output wire [15:0]  pcu163_operand_a,
  output wire [15:0]  pcu163_operand_b,
  output wire                       pcu164_start,
  output wire [4:0]    pcu164_opcode,
  output wire [15:0]  pcu164_operand_a,
  output wire [15:0]  pcu164_operand_b,
  output wire                       pcu165_start,
  output wire [4:0]    pcu165_opcode,
  output wire [15:0]  pcu165_operand_a,
  output wire [15:0]  pcu165_operand_b,
  output wire                       pcu166_start,
  output wire [4:0]    pcu166_opcode,
  output wire [15:0]  pcu166_operand_a,
  output wire [15:0]  pcu166_operand_b,
  output wire                       pcu167_start,
  output wire [4:0]    pcu167_opcode,
  output wire [15:0]  pcu167_operand_a,
  output wire [15:0]  pcu167_operand_b,
  output wire                       pcu168_start,
  output wire [4:0]    pcu168_opcode,
  output wire [15:0]  pcu168_operand_a,
  output wire [15:0]  pcu168_operand_b,
  output wire                       pcu169_start,
  output wire [4:0]    pcu169_opcode,
  output wire [15:0]  pcu169_operand_a,
  output wire [15:0]  pcu169_operand_b,
  output wire                       pcu170_start,
  output wire [4:0]    pcu170_opcode,
  output wire [15:0]  pcu170_operand_a,
  output wire [15:0]  pcu170_operand_b,
  output wire                       pcu171_start,
  output wire [4:0]    pcu171_opcode,
  output wire [15:0]  pcu171_operand_a,
  output wire [15:0]  pcu171_operand_b,
  output wire                       pcu172_start,
  output wire [4:0]    pcu172_opcode,
  output wire [15:0]  pcu172_operand_a,
  output wire [15:0]  pcu172_operand_b,
  output wire                       pcu173_start,
  output wire [4:0]    pcu173_opcode,
  output wire [15:0]  pcu173_operand_a,
  output wire [15:0]  pcu173_operand_b,
  output wire                       pcu174_start,
  output wire [4:0]    pcu174_opcode,
  output wire [15:0]  pcu174_operand_a,
  output wire [15:0]  pcu174_operand_b,
  output wire                       pcu175_start,
  output wire [4:0]    pcu175_opcode,
  output wire [15:0]  pcu175_operand_a,
  output wire [15:0]  pcu175_operand_b,
  output wire                       pcu176_start,
  output wire [4:0]    pcu176_opcode,
  output wire [15:0]  pcu176_operand_a,
  output wire [15:0]  pcu176_operand_b,
  output wire                       pcu177_start,
  output wire [4:0]    pcu177_opcode,
  output wire [15:0]  pcu177_operand_a,
  output wire [15:0]  pcu177_operand_b,
  output wire                       pcu178_start,
  output wire [4:0]    pcu178_opcode,
  output wire [15:0]  pcu178_operand_a,
  output wire [15:0]  pcu178_operand_b,
  output wire                       pcu179_start,
  output wire [4:0]    pcu179_opcode,
  output wire [15:0]  pcu179_operand_a,
  output wire [15:0]  pcu179_operand_b,
  output wire                       pcu180_start,
  output wire [4:0]    pcu180_opcode,
  output wire [15:0]  pcu180_operand_a,
  output wire [15:0]  pcu180_operand_b,
  output wire                       pcu181_start,
  output wire [4:0]    pcu181_opcode,
  output wire [15:0]  pcu181_operand_a,
  output wire [15:0]  pcu181_operand_b,
  output wire                       pcu182_start,
  output wire [4:0]    pcu182_opcode,
  output wire [15:0]  pcu182_operand_a,
  output wire [15:0]  pcu182_operand_b,
  output wire                       pcu183_start,
  output wire [4:0]    pcu183_opcode,
  output wire [15:0]  pcu183_operand_a,
  output wire [15:0]  pcu183_operand_b,
  output wire                       pcu184_start,
  output wire [4:0]    pcu184_opcode,
  output wire [15:0]  pcu184_operand_a,
  output wire [15:0]  pcu184_operand_b,
  output wire                       pcu185_start,
  output wire [4:0]    pcu185_opcode,
  output wire [15:0]  pcu185_operand_a,
  output wire [15:0]  pcu185_operand_b,
  output wire                       pcu186_start,
  output wire [4:0]    pcu186_opcode,
  output wire [15:0]  pcu186_operand_a,
  output wire [15:0]  pcu186_operand_b,
  output wire                       pcu187_start,
  output wire [4:0]    pcu187_opcode,
  output wire [15:0]  pcu187_operand_a,
  output wire [15:0]  pcu187_operand_b,
  output wire                       pcu188_start,
  output wire [4:0]    pcu188_opcode,
  output wire [15:0]  pcu188_operand_a,
  output wire [15:0]  pcu188_operand_b,
  output wire                       pcu189_start,
  output wire [4:0]    pcu189_opcode,
  output wire [15:0]  pcu189_operand_a,
  output wire [15:0]  pcu189_operand_b,
  output wire                       pcu190_start,
  output wire [4:0]    pcu190_opcode,
  output wire [15:0]  pcu190_operand_a,
  output wire [15:0]  pcu190_operand_b,
  output wire                       pcu191_start,
  output wire [4:0]    pcu191_opcode,
  output wire [15:0]  pcu191_operand_a,
  output wire [15:0]  pcu191_operand_b,
  output wire                       pcu192_start,
  output wire [4:0]    pcu192_opcode,
  output wire [15:0]  pcu192_operand_a,
  output wire [15:0]  pcu192_operand_b,
  output wire                       pcu193_start,
  output wire [4:0]    pcu193_opcode,
  output wire [15:0]  pcu193_operand_a,
  output wire [15:0]  pcu193_operand_b,
  output wire                       pcu194_start,
  output wire [4:0]    pcu194_opcode,
  output wire [15:0]  pcu194_operand_a,
  output wire [15:0]  pcu194_operand_b,
  output wire                       pcu195_start,
  output wire [4:0]    pcu195_opcode,
  output wire [15:0]  pcu195_operand_a,
  output wire [15:0]  pcu195_operand_b,
  output wire                       pcu196_start,
  output wire [4:0]    pcu196_opcode,
  output wire [15:0]  pcu196_operand_a,
  output wire [15:0]  pcu196_operand_b,
  output wire                       pcu197_start,
  output wire [4:0]    pcu197_opcode,
  output wire [15:0]  pcu197_operand_a,
  output wire [15:0]  pcu197_operand_b,
  output wire                       pcu198_start,
  output wire [4:0]    pcu198_opcode,
  output wire [15:0]  pcu198_operand_a,
  output wire [15:0]  pcu198_operand_b,
  output wire                       pcu199_start,
  output wire [4:0]    pcu199_opcode,
  output wire [15:0]  pcu199_operand_a,
  output wire [15:0]  pcu199_operand_b,
  output wire                       pcu200_start,
  output wire [4:0]    pcu200_opcode,
  output wire [15:0]  pcu200_operand_a,
  output wire [15:0]  pcu200_operand_b,
  output wire                       pcu201_start,
  output wire [4:0]    pcu201_opcode,
  output wire [15:0]  pcu201_operand_a,
  output wire [15:0]  pcu201_operand_b,
  output wire                       pcu202_start,
  output wire [4:0]    pcu202_opcode,
  output wire [15:0]  pcu202_operand_a,
  output wire [15:0]  pcu202_operand_b,
  output wire                       pcu203_start,
  output wire [4:0]    pcu203_opcode,
  output wire [15:0]  pcu203_operand_a,
  output wire [15:0]  pcu203_operand_b,
  output wire                       pcu204_start,
  output wire [4:0]    pcu204_opcode,
  output wire [15:0]  pcu204_operand_a,
  output wire [15:0]  pcu204_operand_b,
  output wire                       pcu205_start,
  output wire [4:0]    pcu205_opcode,
  output wire [15:0]  pcu205_operand_a,
  output wire [15:0]  pcu205_operand_b,
  output wire                       pcu206_start,
  output wire [4:0]    pcu206_opcode,
  output wire [15:0]  pcu206_operand_a,
  output wire [15:0]  pcu206_operand_b,
  output wire                       pcu207_start,
  output wire [4:0]    pcu207_opcode,
  output wire [15:0]  pcu207_operand_a,
  output wire [15:0]  pcu207_operand_b,
  output wire                       pcu208_start,
  output wire [4:0]    pcu208_opcode,
  output wire [15:0]  pcu208_operand_a,
  output wire [15:0]  pcu208_operand_b,
  output wire                       pcu209_start,
  output wire [4:0]    pcu209_opcode,
  output wire [15:0]  pcu209_operand_a,
  output wire [15:0]  pcu209_operand_b,
  output wire                       pcu210_start,
  output wire [4:0]    pcu210_opcode,
  output wire [15:0]  pcu210_operand_a,
  output wire [15:0]  pcu210_operand_b,
  output wire                       pcu211_start,
  output wire [4:0]    pcu211_opcode,
  output wire [15:0]  pcu211_operand_a,
  output wire [15:0]  pcu211_operand_b,
  output wire                       pcu212_start,
  output wire [4:0]    pcu212_opcode,
  output wire [15:0]  pcu212_operand_a,
  output wire [15:0]  pcu212_operand_b,
  output wire                       pcu213_start,
  output wire [4:0]    pcu213_opcode,
  output wire [15:0]  pcu213_operand_a,
  output wire [15:0]  pcu213_operand_b,
  output wire                       pcu214_start,
  output wire [4:0]    pcu214_opcode,
  output wire [15:0]  pcu214_operand_a,
  output wire [15:0]  pcu214_operand_b,
  output wire                       pcu215_start,
  output wire [4:0]    pcu215_opcode,
  output wire [15:0]  pcu215_operand_a,
  output wire [15:0]  pcu215_operand_b,
  output wire                       pcu216_start,
  output wire [4:0]    pcu216_opcode,
  output wire [15:0]  pcu216_operand_a,
  output wire [15:0]  pcu216_operand_b,
  output wire                       pcu217_start,
  output wire [4:0]    pcu217_opcode,
  output wire [15:0]  pcu217_operand_a,
  output wire [15:0]  pcu217_operand_b,
  output wire                       pcu218_start,
  output wire [4:0]    pcu218_opcode,
  output wire [15:0]  pcu218_operand_a,
  output wire [15:0]  pcu218_operand_b,
  output wire                       pcu219_start,
  output wire [4:0]    pcu219_opcode,
  output wire [15:0]  pcu219_operand_a,
  output wire [15:0]  pcu219_operand_b,
  output wire                       pcu220_start,
  output wire [4:0]    pcu220_opcode,
  output wire [15:0]  pcu220_operand_a,
  output wire [15:0]  pcu220_operand_b,
  output wire                       pcu221_start,
  output wire [4:0]    pcu221_opcode,
  output wire [15:0]  pcu221_operand_a,
  output wire [15:0]  pcu221_operand_b,
  output wire                       pcu222_start,
  output wire [4:0]    pcu222_opcode,
  output wire [15:0]  pcu222_operand_a,
  output wire [15:0]  pcu222_operand_b,
  output wire                       pcu223_start,
  output wire [4:0]    pcu223_opcode,
  output wire [15:0]  pcu223_operand_a,
  output wire [15:0]  pcu223_operand_b,
  output wire                       pcu224_start,
  output wire [4:0]    pcu224_opcode,
  output wire [15:0]  pcu224_operand_a,
  output wire [15:0]  pcu224_operand_b,
  output wire                       pcu225_start,
  output wire [4:0]    pcu225_opcode,
  output wire [15:0]  pcu225_operand_a,
  output wire [15:0]  pcu225_operand_b,
  output wire                       pcu226_start,
  output wire [4:0]    pcu226_opcode,
  output wire [15:0]  pcu226_operand_a,
  output wire [15:0]  pcu226_operand_b,
  output wire                       pcu227_start,
  output wire [4:0]    pcu227_opcode,
  output wire [15:0]  pcu227_operand_a,
  output wire [15:0]  pcu227_operand_b,
  output wire                       pcu228_start,
  output wire [4:0]    pcu228_opcode,
  output wire [15:0]  pcu228_operand_a,
  output wire [15:0]  pcu228_operand_b,
  output wire                       pcu229_start,
  output wire [4:0]    pcu229_opcode,
  output wire [15:0]  pcu229_operand_a,
  output wire [15:0]  pcu229_operand_b,
  output wire                       pcu230_start,
  output wire [4:0]    pcu230_opcode,
  output wire [15:0]  pcu230_operand_a,
  output wire [15:0]  pcu230_operand_b,
  output wire                       pcu231_start,
  output wire [4:0]    pcu231_opcode,
  output wire [15:0]  pcu231_operand_a,
  output wire [15:0]  pcu231_operand_b,
  output wire                       pcu232_start,
  output wire [4:0]    pcu232_opcode,
  output wire [15:0]  pcu232_operand_a,
  output wire [15:0]  pcu232_operand_b,
  output wire                       pcu233_start,
  output wire [4:0]    pcu233_opcode,
  output wire [15:0]  pcu233_operand_a,
  output wire [15:0]  pcu233_operand_b,
  output wire                       pcu234_start,
  output wire [4:0]    pcu234_opcode,
  output wire [15:0]  pcu234_operand_a,
  output wire [15:0]  pcu234_operand_b,
  output wire                       pcu235_start,
  output wire [4:0]    pcu235_opcode,
  output wire [15:0]  pcu235_operand_a,
  output wire [15:0]  pcu235_operand_b,
  output wire                       pcu236_start,
  output wire [4:0]    pcu236_opcode,
  output wire [15:0]  pcu236_operand_a,
  output wire [15:0]  pcu236_operand_b,
  output wire                       pcu237_start,
  output wire [4:0]    pcu237_opcode,
  output wire [15:0]  pcu237_operand_a,
  output wire [15:0]  pcu237_operand_b,
  output wire                       pcu238_start,
  output wire [4:0]    pcu238_opcode,
  output wire [15:0]  pcu238_operand_a,
  output wire [15:0]  pcu238_operand_b,
  output wire                       pcu239_start,
  output wire [4:0]    pcu239_opcode,
  output wire [15:0]  pcu239_operand_a,
  output wire [15:0]  pcu239_operand_b,
  output wire                       pcu240_start,
  output wire [4:0]    pcu240_opcode,
  output wire [15:0]  pcu240_operand_a,
  output wire [15:0]  pcu240_operand_b,
  output wire                       pcu241_start,
  output wire [4:0]    pcu241_opcode,
  output wire [15:0]  pcu241_operand_a,
  output wire [15:0]  pcu241_operand_b,
  output wire                       pcu242_start,
  output wire [4:0]    pcu242_opcode,
  output wire [15:0]  pcu242_operand_a,
  output wire [15:0]  pcu242_operand_b,
  output wire                       pcu243_start,
  output wire [4:0]    pcu243_opcode,
  output wire [15:0]  pcu243_operand_a,
  output wire [15:0]  pcu243_operand_b,
  output wire                       pcu244_start,
  output wire [4:0]    pcu244_opcode,
  output wire [15:0]  pcu244_operand_a,
  output wire [15:0]  pcu244_operand_b,
  output wire                       pcu245_start,
  output wire [4:0]    pcu245_opcode,
  output wire [15:0]  pcu245_operand_a,
  output wire [15:0]  pcu245_operand_b,
  output wire                       pcu246_start,
  output wire [4:0]    pcu246_opcode,
  output wire [15:0]  pcu246_operand_a,
  output wire [15:0]  pcu246_operand_b,
  output wire                       pcu247_start,
  output wire [4:0]    pcu247_opcode,
  output wire [15:0]  pcu247_operand_a,
  output wire [15:0]  pcu247_operand_b,
  output wire                       pcu248_start,
  output wire [4:0]    pcu248_opcode,
  output wire [15:0]  pcu248_operand_a,
  output wire [15:0]  pcu248_operand_b,
  output wire                       pcu249_start,
  output wire [4:0]    pcu249_opcode,
  output wire [15:0]  pcu249_operand_a,
  output wire [15:0]  pcu249_operand_b,
  output wire                       pcu250_start,
  output wire [4:0]    pcu250_opcode,
  output wire [15:0]  pcu250_operand_a,
  output wire [15:0]  pcu250_operand_b,
  output wire                       pcu251_start,
  output wire [4:0]    pcu251_opcode,
  output wire [15:0]  pcu251_operand_a,
  output wire [15:0]  pcu251_operand_b,
  output wire                       pcu252_start,
  output wire [4:0]    pcu252_opcode,
  output wire [15:0]  pcu252_operand_a,
  output wire [15:0]  pcu252_operand_b,
  output wire                       pcu253_start,
  output wire [4:0]    pcu253_opcode,
  output wire [15:0]  pcu253_operand_a,
  output wire [15:0]  pcu253_operand_b,
  output wire                       pcu254_start,
  output wire [4:0]    pcu254_opcode,
  output wire [15:0]  pcu254_operand_a,
  output wire [15:0]  pcu254_operand_b,
  output wire                       pcu255_start,
  output wire [4:0]    pcu255_opcode,
  output wire [15:0]  pcu255_operand_a,
  output wire [15:0]  pcu255_operand_b
);

  // ---- 任务分发 (单任务仲裁, 支持目标 PCU 直接路由) ----
  wire [4:0]  op = task_opcode;
  wire [15:0] opa = task_operand_a;
  wire [15:0] opb = task_operand_b;
  wire [7:0] tgt = task_target_pcu;

  // task_ready: 单周期 ack (简化为 1 周期握手)
  assign task_ready = task_valid_in;

  assign pcu000_start     = task_valid_in && (tgt == 8'd0);
  assign pcu000_opcode     = task_valid_in && (tgt == 8'd0) ? op  : 5'd0;
  assign pcu000_operand_a  = task_valid_in && (tgt == 8'd0) ? opa : 16'd0;
  assign pcu000_operand_b  = task_valid_in && (tgt == 8'd0) ? opb : 16'd0;
  assign pcu001_start     = task_valid_in && (tgt == 8'd1);
  assign pcu001_opcode     = task_valid_in && (tgt == 8'd1) ? op  : 5'd0;
  assign pcu001_operand_a  = task_valid_in && (tgt == 8'd1) ? opa : 16'd0;
  assign pcu001_operand_b  = task_valid_in && (tgt == 8'd1) ? opb : 16'd0;
  assign pcu002_start     = task_valid_in && (tgt == 8'd2);
  assign pcu002_opcode     = task_valid_in && (tgt == 8'd2) ? op  : 5'd0;
  assign pcu002_operand_a  = task_valid_in && (tgt == 8'd2) ? opa : 16'd0;
  assign pcu002_operand_b  = task_valid_in && (tgt == 8'd2) ? opb : 16'd0;
  assign pcu003_start     = task_valid_in && (tgt == 8'd3);
  assign pcu003_opcode     = task_valid_in && (tgt == 8'd3) ? op  : 5'd0;
  assign pcu003_operand_a  = task_valid_in && (tgt == 8'd3) ? opa : 16'd0;
  assign pcu003_operand_b  = task_valid_in && (tgt == 8'd3) ? opb : 16'd0;
  assign pcu004_start     = task_valid_in && (tgt == 8'd4);
  assign pcu004_opcode     = task_valid_in && (tgt == 8'd4) ? op  : 5'd0;
  assign pcu004_operand_a  = task_valid_in && (tgt == 8'd4) ? opa : 16'd0;
  assign pcu004_operand_b  = task_valid_in && (tgt == 8'd4) ? opb : 16'd0;
  assign pcu005_start     = task_valid_in && (tgt == 8'd5);
  assign pcu005_opcode     = task_valid_in && (tgt == 8'd5) ? op  : 5'd0;
  assign pcu005_operand_a  = task_valid_in && (tgt == 8'd5) ? opa : 16'd0;
  assign pcu005_operand_b  = task_valid_in && (tgt == 8'd5) ? opb : 16'd0;
  assign pcu006_start     = task_valid_in && (tgt == 8'd6);
  assign pcu006_opcode     = task_valid_in && (tgt == 8'd6) ? op  : 5'd0;
  assign pcu006_operand_a  = task_valid_in && (tgt == 8'd6) ? opa : 16'd0;
  assign pcu006_operand_b  = task_valid_in && (tgt == 8'd6) ? opb : 16'd0;
  assign pcu007_start     = task_valid_in && (tgt == 8'd7);
  assign pcu007_opcode     = task_valid_in && (tgt == 8'd7) ? op  : 5'd0;
  assign pcu007_operand_a  = task_valid_in && (tgt == 8'd7) ? opa : 16'd0;
  assign pcu007_operand_b  = task_valid_in && (tgt == 8'd7) ? opb : 16'd0;
  assign pcu008_start     = task_valid_in && (tgt == 8'd8);
  assign pcu008_opcode     = task_valid_in && (tgt == 8'd8) ? op  : 5'd0;
  assign pcu008_operand_a  = task_valid_in && (tgt == 8'd8) ? opa : 16'd0;
  assign pcu008_operand_b  = task_valid_in && (tgt == 8'd8) ? opb : 16'd0;
  assign pcu009_start     = task_valid_in && (tgt == 8'd9);
  assign pcu009_opcode     = task_valid_in && (tgt == 8'd9) ? op  : 5'd0;
  assign pcu009_operand_a  = task_valid_in && (tgt == 8'd9) ? opa : 16'd0;
  assign pcu009_operand_b  = task_valid_in && (tgt == 8'd9) ? opb : 16'd0;
  assign pcu010_start     = task_valid_in && (tgt == 8'd10);
  assign pcu010_opcode     = task_valid_in && (tgt == 8'd10) ? op  : 5'd0;
  assign pcu010_operand_a  = task_valid_in && (tgt == 8'd10) ? opa : 16'd0;
  assign pcu010_operand_b  = task_valid_in && (tgt == 8'd10) ? opb : 16'd0;
  assign pcu011_start     = task_valid_in && (tgt == 8'd11);
  assign pcu011_opcode     = task_valid_in && (tgt == 8'd11) ? op  : 5'd0;
  assign pcu011_operand_a  = task_valid_in && (tgt == 8'd11) ? opa : 16'd0;
  assign pcu011_operand_b  = task_valid_in && (tgt == 8'd11) ? opb : 16'd0;
  assign pcu012_start     = task_valid_in && (tgt == 8'd12);
  assign pcu012_opcode     = task_valid_in && (tgt == 8'd12) ? op  : 5'd0;
  assign pcu012_operand_a  = task_valid_in && (tgt == 8'd12) ? opa : 16'd0;
  assign pcu012_operand_b  = task_valid_in && (tgt == 8'd12) ? opb : 16'd0;
  assign pcu013_start     = task_valid_in && (tgt == 8'd13);
  assign pcu013_opcode     = task_valid_in && (tgt == 8'd13) ? op  : 5'd0;
  assign pcu013_operand_a  = task_valid_in && (tgt == 8'd13) ? opa : 16'd0;
  assign pcu013_operand_b  = task_valid_in && (tgt == 8'd13) ? opb : 16'd0;
  assign pcu014_start     = task_valid_in && (tgt == 8'd14);
  assign pcu014_opcode     = task_valid_in && (tgt == 8'd14) ? op  : 5'd0;
  assign pcu014_operand_a  = task_valid_in && (tgt == 8'd14) ? opa : 16'd0;
  assign pcu014_operand_b  = task_valid_in && (tgt == 8'd14) ? opb : 16'd0;
  assign pcu015_start     = task_valid_in && (tgt == 8'd15);
  assign pcu015_opcode     = task_valid_in && (tgt == 8'd15) ? op  : 5'd0;
  assign pcu015_operand_a  = task_valid_in && (tgt == 8'd15) ? opa : 16'd0;
  assign pcu015_operand_b  = task_valid_in && (tgt == 8'd15) ? opb : 16'd0;
  assign pcu016_start     = task_valid_in && (tgt == 8'd16);
  assign pcu016_opcode     = task_valid_in && (tgt == 8'd16) ? op  : 5'd0;
  assign pcu016_operand_a  = task_valid_in && (tgt == 8'd16) ? opa : 16'd0;
  assign pcu016_operand_b  = task_valid_in && (tgt == 8'd16) ? opb : 16'd0;
  assign pcu017_start     = task_valid_in && (tgt == 8'd17);
  assign pcu017_opcode     = task_valid_in && (tgt == 8'd17) ? op  : 5'd0;
  assign pcu017_operand_a  = task_valid_in && (tgt == 8'd17) ? opa : 16'd0;
  assign pcu017_operand_b  = task_valid_in && (tgt == 8'd17) ? opb : 16'd0;
  assign pcu018_start     = task_valid_in && (tgt == 8'd18);
  assign pcu018_opcode     = task_valid_in && (tgt == 8'd18) ? op  : 5'd0;
  assign pcu018_operand_a  = task_valid_in && (tgt == 8'd18) ? opa : 16'd0;
  assign pcu018_operand_b  = task_valid_in && (tgt == 8'd18) ? opb : 16'd0;
  assign pcu019_start     = task_valid_in && (tgt == 8'd19);
  assign pcu019_opcode     = task_valid_in && (tgt == 8'd19) ? op  : 5'd0;
  assign pcu019_operand_a  = task_valid_in && (tgt == 8'd19) ? opa : 16'd0;
  assign pcu019_operand_b  = task_valid_in && (tgt == 8'd19) ? opb : 16'd0;
  assign pcu020_start     = task_valid_in && (tgt == 8'd20);
  assign pcu020_opcode     = task_valid_in && (tgt == 8'd20) ? op  : 5'd0;
  assign pcu020_operand_a  = task_valid_in && (tgt == 8'd20) ? opa : 16'd0;
  assign pcu020_operand_b  = task_valid_in && (tgt == 8'd20) ? opb : 16'd0;
  assign pcu021_start     = task_valid_in && (tgt == 8'd21);
  assign pcu021_opcode     = task_valid_in && (tgt == 8'd21) ? op  : 5'd0;
  assign pcu021_operand_a  = task_valid_in && (tgt == 8'd21) ? opa : 16'd0;
  assign pcu021_operand_b  = task_valid_in && (tgt == 8'd21) ? opb : 16'd0;
  assign pcu022_start     = task_valid_in && (tgt == 8'd22);
  assign pcu022_opcode     = task_valid_in && (tgt == 8'd22) ? op  : 5'd0;
  assign pcu022_operand_a  = task_valid_in && (tgt == 8'd22) ? opa : 16'd0;
  assign pcu022_operand_b  = task_valid_in && (tgt == 8'd22) ? opb : 16'd0;
  assign pcu023_start     = task_valid_in && (tgt == 8'd23);
  assign pcu023_opcode     = task_valid_in && (tgt == 8'd23) ? op  : 5'd0;
  assign pcu023_operand_a  = task_valid_in && (tgt == 8'd23) ? opa : 16'd0;
  assign pcu023_operand_b  = task_valid_in && (tgt == 8'd23) ? opb : 16'd0;
  assign pcu024_start     = task_valid_in && (tgt == 8'd24);
  assign pcu024_opcode     = task_valid_in && (tgt == 8'd24) ? op  : 5'd0;
  assign pcu024_operand_a  = task_valid_in && (tgt == 8'd24) ? opa : 16'd0;
  assign pcu024_operand_b  = task_valid_in && (tgt == 8'd24) ? opb : 16'd0;
  assign pcu025_start     = task_valid_in && (tgt == 8'd25);
  assign pcu025_opcode     = task_valid_in && (tgt == 8'd25) ? op  : 5'd0;
  assign pcu025_operand_a  = task_valid_in && (tgt == 8'd25) ? opa : 16'd0;
  assign pcu025_operand_b  = task_valid_in && (tgt == 8'd25) ? opb : 16'd0;
  assign pcu026_start     = task_valid_in && (tgt == 8'd26);
  assign pcu026_opcode     = task_valid_in && (tgt == 8'd26) ? op  : 5'd0;
  assign pcu026_operand_a  = task_valid_in && (tgt == 8'd26) ? opa : 16'd0;
  assign pcu026_operand_b  = task_valid_in && (tgt == 8'd26) ? opb : 16'd0;
  assign pcu027_start     = task_valid_in && (tgt == 8'd27);
  assign pcu027_opcode     = task_valid_in && (tgt == 8'd27) ? op  : 5'd0;
  assign pcu027_operand_a  = task_valid_in && (tgt == 8'd27) ? opa : 16'd0;
  assign pcu027_operand_b  = task_valid_in && (tgt == 8'd27) ? opb : 16'd0;
  assign pcu028_start     = task_valid_in && (tgt == 8'd28);
  assign pcu028_opcode     = task_valid_in && (tgt == 8'd28) ? op  : 5'd0;
  assign pcu028_operand_a  = task_valid_in && (tgt == 8'd28) ? opa : 16'd0;
  assign pcu028_operand_b  = task_valid_in && (tgt == 8'd28) ? opb : 16'd0;
  assign pcu029_start     = task_valid_in && (tgt == 8'd29);
  assign pcu029_opcode     = task_valid_in && (tgt == 8'd29) ? op  : 5'd0;
  assign pcu029_operand_a  = task_valid_in && (tgt == 8'd29) ? opa : 16'd0;
  assign pcu029_operand_b  = task_valid_in && (tgt == 8'd29) ? opb : 16'd0;
  assign pcu030_start     = task_valid_in && (tgt == 8'd30);
  assign pcu030_opcode     = task_valid_in && (tgt == 8'd30) ? op  : 5'd0;
  assign pcu030_operand_a  = task_valid_in && (tgt == 8'd30) ? opa : 16'd0;
  assign pcu030_operand_b  = task_valid_in && (tgt == 8'd30) ? opb : 16'd0;
  assign pcu031_start     = task_valid_in && (tgt == 8'd31);
  assign pcu031_opcode     = task_valid_in && (tgt == 8'd31) ? op  : 5'd0;
  assign pcu031_operand_a  = task_valid_in && (tgt == 8'd31) ? opa : 16'd0;
  assign pcu031_operand_b  = task_valid_in && (tgt == 8'd31) ? opb : 16'd0;
  assign pcu032_start     = task_valid_in && (tgt == 8'd32);
  assign pcu032_opcode     = task_valid_in && (tgt == 8'd32) ? op  : 5'd0;
  assign pcu032_operand_a  = task_valid_in && (tgt == 8'd32) ? opa : 16'd0;
  assign pcu032_operand_b  = task_valid_in && (tgt == 8'd32) ? opb : 16'd0;
  assign pcu033_start     = task_valid_in && (tgt == 8'd33);
  assign pcu033_opcode     = task_valid_in && (tgt == 8'd33) ? op  : 5'd0;
  assign pcu033_operand_a  = task_valid_in && (tgt == 8'd33) ? opa : 16'd0;
  assign pcu033_operand_b  = task_valid_in && (tgt == 8'd33) ? opb : 16'd0;
  assign pcu034_start     = task_valid_in && (tgt == 8'd34);
  assign pcu034_opcode     = task_valid_in && (tgt == 8'd34) ? op  : 5'd0;
  assign pcu034_operand_a  = task_valid_in && (tgt == 8'd34) ? opa : 16'd0;
  assign pcu034_operand_b  = task_valid_in && (tgt == 8'd34) ? opb : 16'd0;
  assign pcu035_start     = task_valid_in && (tgt == 8'd35);
  assign pcu035_opcode     = task_valid_in && (tgt == 8'd35) ? op  : 5'd0;
  assign pcu035_operand_a  = task_valid_in && (tgt == 8'd35) ? opa : 16'd0;
  assign pcu035_operand_b  = task_valid_in && (tgt == 8'd35) ? opb : 16'd0;
  assign pcu036_start     = task_valid_in && (tgt == 8'd36);
  assign pcu036_opcode     = task_valid_in && (tgt == 8'd36) ? op  : 5'd0;
  assign pcu036_operand_a  = task_valid_in && (tgt == 8'd36) ? opa : 16'd0;
  assign pcu036_operand_b  = task_valid_in && (tgt == 8'd36) ? opb : 16'd0;
  assign pcu037_start     = task_valid_in && (tgt == 8'd37);
  assign pcu037_opcode     = task_valid_in && (tgt == 8'd37) ? op  : 5'd0;
  assign pcu037_operand_a  = task_valid_in && (tgt == 8'd37) ? opa : 16'd0;
  assign pcu037_operand_b  = task_valid_in && (tgt == 8'd37) ? opb : 16'd0;
  assign pcu038_start     = task_valid_in && (tgt == 8'd38);
  assign pcu038_opcode     = task_valid_in && (tgt == 8'd38) ? op  : 5'd0;
  assign pcu038_operand_a  = task_valid_in && (tgt == 8'd38) ? opa : 16'd0;
  assign pcu038_operand_b  = task_valid_in && (tgt == 8'd38) ? opb : 16'd0;
  assign pcu039_start     = task_valid_in && (tgt == 8'd39);
  assign pcu039_opcode     = task_valid_in && (tgt == 8'd39) ? op  : 5'd0;
  assign pcu039_operand_a  = task_valid_in && (tgt == 8'd39) ? opa : 16'd0;
  assign pcu039_operand_b  = task_valid_in && (tgt == 8'd39) ? opb : 16'd0;
  assign pcu040_start     = task_valid_in && (tgt == 8'd40);
  assign pcu040_opcode     = task_valid_in && (tgt == 8'd40) ? op  : 5'd0;
  assign pcu040_operand_a  = task_valid_in && (tgt == 8'd40) ? opa : 16'd0;
  assign pcu040_operand_b  = task_valid_in && (tgt == 8'd40) ? opb : 16'd0;
  assign pcu041_start     = task_valid_in && (tgt == 8'd41);
  assign pcu041_opcode     = task_valid_in && (tgt == 8'd41) ? op  : 5'd0;
  assign pcu041_operand_a  = task_valid_in && (tgt == 8'd41) ? opa : 16'd0;
  assign pcu041_operand_b  = task_valid_in && (tgt == 8'd41) ? opb : 16'd0;
  assign pcu042_start     = task_valid_in && (tgt == 8'd42);
  assign pcu042_opcode     = task_valid_in && (tgt == 8'd42) ? op  : 5'd0;
  assign pcu042_operand_a  = task_valid_in && (tgt == 8'd42) ? opa : 16'd0;
  assign pcu042_operand_b  = task_valid_in && (tgt == 8'd42) ? opb : 16'd0;
  assign pcu043_start     = task_valid_in && (tgt == 8'd43);
  assign pcu043_opcode     = task_valid_in && (tgt == 8'd43) ? op  : 5'd0;
  assign pcu043_operand_a  = task_valid_in && (tgt == 8'd43) ? opa : 16'd0;
  assign pcu043_operand_b  = task_valid_in && (tgt == 8'd43) ? opb : 16'd0;
  assign pcu044_start     = task_valid_in && (tgt == 8'd44);
  assign pcu044_opcode     = task_valid_in && (tgt == 8'd44) ? op  : 5'd0;
  assign pcu044_operand_a  = task_valid_in && (tgt == 8'd44) ? opa : 16'd0;
  assign pcu044_operand_b  = task_valid_in && (tgt == 8'd44) ? opb : 16'd0;
  assign pcu045_start     = task_valid_in && (tgt == 8'd45);
  assign pcu045_opcode     = task_valid_in && (tgt == 8'd45) ? op  : 5'd0;
  assign pcu045_operand_a  = task_valid_in && (tgt == 8'd45) ? opa : 16'd0;
  assign pcu045_operand_b  = task_valid_in && (tgt == 8'd45) ? opb : 16'd0;
  assign pcu046_start     = task_valid_in && (tgt == 8'd46);
  assign pcu046_opcode     = task_valid_in && (tgt == 8'd46) ? op  : 5'd0;
  assign pcu046_operand_a  = task_valid_in && (tgt == 8'd46) ? opa : 16'd0;
  assign pcu046_operand_b  = task_valid_in && (tgt == 8'd46) ? opb : 16'd0;
  assign pcu047_start     = task_valid_in && (tgt == 8'd47);
  assign pcu047_opcode     = task_valid_in && (tgt == 8'd47) ? op  : 5'd0;
  assign pcu047_operand_a  = task_valid_in && (tgt == 8'd47) ? opa : 16'd0;
  assign pcu047_operand_b  = task_valid_in && (tgt == 8'd47) ? opb : 16'd0;
  assign pcu048_start     = task_valid_in && (tgt == 8'd48);
  assign pcu048_opcode     = task_valid_in && (tgt == 8'd48) ? op  : 5'd0;
  assign pcu048_operand_a  = task_valid_in && (tgt == 8'd48) ? opa : 16'd0;
  assign pcu048_operand_b  = task_valid_in && (tgt == 8'd48) ? opb : 16'd0;
  assign pcu049_start     = task_valid_in && (tgt == 8'd49);
  assign pcu049_opcode     = task_valid_in && (tgt == 8'd49) ? op  : 5'd0;
  assign pcu049_operand_a  = task_valid_in && (tgt == 8'd49) ? opa : 16'd0;
  assign pcu049_operand_b  = task_valid_in && (tgt == 8'd49) ? opb : 16'd0;
  assign pcu050_start     = task_valid_in && (tgt == 8'd50);
  assign pcu050_opcode     = task_valid_in && (tgt == 8'd50) ? op  : 5'd0;
  assign pcu050_operand_a  = task_valid_in && (tgt == 8'd50) ? opa : 16'd0;
  assign pcu050_operand_b  = task_valid_in && (tgt == 8'd50) ? opb : 16'd0;
  assign pcu051_start     = task_valid_in && (tgt == 8'd51);
  assign pcu051_opcode     = task_valid_in && (tgt == 8'd51) ? op  : 5'd0;
  assign pcu051_operand_a  = task_valid_in && (tgt == 8'd51) ? opa : 16'd0;
  assign pcu051_operand_b  = task_valid_in && (tgt == 8'd51) ? opb : 16'd0;
  assign pcu052_start     = task_valid_in && (tgt == 8'd52);
  assign pcu052_opcode     = task_valid_in && (tgt == 8'd52) ? op  : 5'd0;
  assign pcu052_operand_a  = task_valid_in && (tgt == 8'd52) ? opa : 16'd0;
  assign pcu052_operand_b  = task_valid_in && (tgt == 8'd52) ? opb : 16'd0;
  assign pcu053_start     = task_valid_in && (tgt == 8'd53);
  assign pcu053_opcode     = task_valid_in && (tgt == 8'd53) ? op  : 5'd0;
  assign pcu053_operand_a  = task_valid_in && (tgt == 8'd53) ? opa : 16'd0;
  assign pcu053_operand_b  = task_valid_in && (tgt == 8'd53) ? opb : 16'd0;
  assign pcu054_start     = task_valid_in && (tgt == 8'd54);
  assign pcu054_opcode     = task_valid_in && (tgt == 8'd54) ? op  : 5'd0;
  assign pcu054_operand_a  = task_valid_in && (tgt == 8'd54) ? opa : 16'd0;
  assign pcu054_operand_b  = task_valid_in && (tgt == 8'd54) ? opb : 16'd0;
  assign pcu055_start     = task_valid_in && (tgt == 8'd55);
  assign pcu055_opcode     = task_valid_in && (tgt == 8'd55) ? op  : 5'd0;
  assign pcu055_operand_a  = task_valid_in && (tgt == 8'd55) ? opa : 16'd0;
  assign pcu055_operand_b  = task_valid_in && (tgt == 8'd55) ? opb : 16'd0;
  assign pcu056_start     = task_valid_in && (tgt == 8'd56);
  assign pcu056_opcode     = task_valid_in && (tgt == 8'd56) ? op  : 5'd0;
  assign pcu056_operand_a  = task_valid_in && (tgt == 8'd56) ? opa : 16'd0;
  assign pcu056_operand_b  = task_valid_in && (tgt == 8'd56) ? opb : 16'd0;
  assign pcu057_start     = task_valid_in && (tgt == 8'd57);
  assign pcu057_opcode     = task_valid_in && (tgt == 8'd57) ? op  : 5'd0;
  assign pcu057_operand_a  = task_valid_in && (tgt == 8'd57) ? opa : 16'd0;
  assign pcu057_operand_b  = task_valid_in && (tgt == 8'd57) ? opb : 16'd0;
  assign pcu058_start     = task_valid_in && (tgt == 8'd58);
  assign pcu058_opcode     = task_valid_in && (tgt == 8'd58) ? op  : 5'd0;
  assign pcu058_operand_a  = task_valid_in && (tgt == 8'd58) ? opa : 16'd0;
  assign pcu058_operand_b  = task_valid_in && (tgt == 8'd58) ? opb : 16'd0;
  assign pcu059_start     = task_valid_in && (tgt == 8'd59);
  assign pcu059_opcode     = task_valid_in && (tgt == 8'd59) ? op  : 5'd0;
  assign pcu059_operand_a  = task_valid_in && (tgt == 8'd59) ? opa : 16'd0;
  assign pcu059_operand_b  = task_valid_in && (tgt == 8'd59) ? opb : 16'd0;
  assign pcu060_start     = task_valid_in && (tgt == 8'd60);
  assign pcu060_opcode     = task_valid_in && (tgt == 8'd60) ? op  : 5'd0;
  assign pcu060_operand_a  = task_valid_in && (tgt == 8'd60) ? opa : 16'd0;
  assign pcu060_operand_b  = task_valid_in && (tgt == 8'd60) ? opb : 16'd0;
  assign pcu061_start     = task_valid_in && (tgt == 8'd61);
  assign pcu061_opcode     = task_valid_in && (tgt == 8'd61) ? op  : 5'd0;
  assign pcu061_operand_a  = task_valid_in && (tgt == 8'd61) ? opa : 16'd0;
  assign pcu061_operand_b  = task_valid_in && (tgt == 8'd61) ? opb : 16'd0;
  assign pcu062_start     = task_valid_in && (tgt == 8'd62);
  assign pcu062_opcode     = task_valid_in && (tgt == 8'd62) ? op  : 5'd0;
  assign pcu062_operand_a  = task_valid_in && (tgt == 8'd62) ? opa : 16'd0;
  assign pcu062_operand_b  = task_valid_in && (tgt == 8'd62) ? opb : 16'd0;
  assign pcu063_start     = task_valid_in && (tgt == 8'd63);
  assign pcu063_opcode     = task_valid_in && (tgt == 8'd63) ? op  : 5'd0;
  assign pcu063_operand_a  = task_valid_in && (tgt == 8'd63) ? opa : 16'd0;
  assign pcu063_operand_b  = task_valid_in && (tgt == 8'd63) ? opb : 16'd0;
  assign pcu064_start     = task_valid_in && (tgt == 8'd64);
  assign pcu064_opcode     = task_valid_in && (tgt == 8'd64) ? op  : 5'd0;
  assign pcu064_operand_a  = task_valid_in && (tgt == 8'd64) ? opa : 16'd0;
  assign pcu064_operand_b  = task_valid_in && (tgt == 8'd64) ? opb : 16'd0;
  assign pcu065_start     = task_valid_in && (tgt == 8'd65);
  assign pcu065_opcode     = task_valid_in && (tgt == 8'd65) ? op  : 5'd0;
  assign pcu065_operand_a  = task_valid_in && (tgt == 8'd65) ? opa : 16'd0;
  assign pcu065_operand_b  = task_valid_in && (tgt == 8'd65) ? opb : 16'd0;
  assign pcu066_start     = task_valid_in && (tgt == 8'd66);
  assign pcu066_opcode     = task_valid_in && (tgt == 8'd66) ? op  : 5'd0;
  assign pcu066_operand_a  = task_valid_in && (tgt == 8'd66) ? opa : 16'd0;
  assign pcu066_operand_b  = task_valid_in && (tgt == 8'd66) ? opb : 16'd0;
  assign pcu067_start     = task_valid_in && (tgt == 8'd67);
  assign pcu067_opcode     = task_valid_in && (tgt == 8'd67) ? op  : 5'd0;
  assign pcu067_operand_a  = task_valid_in && (tgt == 8'd67) ? opa : 16'd0;
  assign pcu067_operand_b  = task_valid_in && (tgt == 8'd67) ? opb : 16'd0;
  assign pcu068_start     = task_valid_in && (tgt == 8'd68);
  assign pcu068_opcode     = task_valid_in && (tgt == 8'd68) ? op  : 5'd0;
  assign pcu068_operand_a  = task_valid_in && (tgt == 8'd68) ? opa : 16'd0;
  assign pcu068_operand_b  = task_valid_in && (tgt == 8'd68) ? opb : 16'd0;
  assign pcu069_start     = task_valid_in && (tgt == 8'd69);
  assign pcu069_opcode     = task_valid_in && (tgt == 8'd69) ? op  : 5'd0;
  assign pcu069_operand_a  = task_valid_in && (tgt == 8'd69) ? opa : 16'd0;
  assign pcu069_operand_b  = task_valid_in && (tgt == 8'd69) ? opb : 16'd0;
  assign pcu070_start     = task_valid_in && (tgt == 8'd70);
  assign pcu070_opcode     = task_valid_in && (tgt == 8'd70) ? op  : 5'd0;
  assign pcu070_operand_a  = task_valid_in && (tgt == 8'd70) ? opa : 16'd0;
  assign pcu070_operand_b  = task_valid_in && (tgt == 8'd70) ? opb : 16'd0;
  assign pcu071_start     = task_valid_in && (tgt == 8'd71);
  assign pcu071_opcode     = task_valid_in && (tgt == 8'd71) ? op  : 5'd0;
  assign pcu071_operand_a  = task_valid_in && (tgt == 8'd71) ? opa : 16'd0;
  assign pcu071_operand_b  = task_valid_in && (tgt == 8'd71) ? opb : 16'd0;
  assign pcu072_start     = task_valid_in && (tgt == 8'd72);
  assign pcu072_opcode     = task_valid_in && (tgt == 8'd72) ? op  : 5'd0;
  assign pcu072_operand_a  = task_valid_in && (tgt == 8'd72) ? opa : 16'd0;
  assign pcu072_operand_b  = task_valid_in && (tgt == 8'd72) ? opb : 16'd0;
  assign pcu073_start     = task_valid_in && (tgt == 8'd73);
  assign pcu073_opcode     = task_valid_in && (tgt == 8'd73) ? op  : 5'd0;
  assign pcu073_operand_a  = task_valid_in && (tgt == 8'd73) ? opa : 16'd0;
  assign pcu073_operand_b  = task_valid_in && (tgt == 8'd73) ? opb : 16'd0;
  assign pcu074_start     = task_valid_in && (tgt == 8'd74);
  assign pcu074_opcode     = task_valid_in && (tgt == 8'd74) ? op  : 5'd0;
  assign pcu074_operand_a  = task_valid_in && (tgt == 8'd74) ? opa : 16'd0;
  assign pcu074_operand_b  = task_valid_in && (tgt == 8'd74) ? opb : 16'd0;
  assign pcu075_start     = task_valid_in && (tgt == 8'd75);
  assign pcu075_opcode     = task_valid_in && (tgt == 8'd75) ? op  : 5'd0;
  assign pcu075_operand_a  = task_valid_in && (tgt == 8'd75) ? opa : 16'd0;
  assign pcu075_operand_b  = task_valid_in && (tgt == 8'd75) ? opb : 16'd0;
  assign pcu076_start     = task_valid_in && (tgt == 8'd76);
  assign pcu076_opcode     = task_valid_in && (tgt == 8'd76) ? op  : 5'd0;
  assign pcu076_operand_a  = task_valid_in && (tgt == 8'd76) ? opa : 16'd0;
  assign pcu076_operand_b  = task_valid_in && (tgt == 8'd76) ? opb : 16'd0;
  assign pcu077_start     = task_valid_in && (tgt == 8'd77);
  assign pcu077_opcode     = task_valid_in && (tgt == 8'd77) ? op  : 5'd0;
  assign pcu077_operand_a  = task_valid_in && (tgt == 8'd77) ? opa : 16'd0;
  assign pcu077_operand_b  = task_valid_in && (tgt == 8'd77) ? opb : 16'd0;
  assign pcu078_start     = task_valid_in && (tgt == 8'd78);
  assign pcu078_opcode     = task_valid_in && (tgt == 8'd78) ? op  : 5'd0;
  assign pcu078_operand_a  = task_valid_in && (tgt == 8'd78) ? opa : 16'd0;
  assign pcu078_operand_b  = task_valid_in && (tgt == 8'd78) ? opb : 16'd0;
  assign pcu079_start     = task_valid_in && (tgt == 8'd79);
  assign pcu079_opcode     = task_valid_in && (tgt == 8'd79) ? op  : 5'd0;
  assign pcu079_operand_a  = task_valid_in && (tgt == 8'd79) ? opa : 16'd0;
  assign pcu079_operand_b  = task_valid_in && (tgt == 8'd79) ? opb : 16'd0;
  assign pcu080_start     = task_valid_in && (tgt == 8'd80);
  assign pcu080_opcode     = task_valid_in && (tgt == 8'd80) ? op  : 5'd0;
  assign pcu080_operand_a  = task_valid_in && (tgt == 8'd80) ? opa : 16'd0;
  assign pcu080_operand_b  = task_valid_in && (tgt == 8'd80) ? opb : 16'd0;
  assign pcu081_start     = task_valid_in && (tgt == 8'd81);
  assign pcu081_opcode     = task_valid_in && (tgt == 8'd81) ? op  : 5'd0;
  assign pcu081_operand_a  = task_valid_in && (tgt == 8'd81) ? opa : 16'd0;
  assign pcu081_operand_b  = task_valid_in && (tgt == 8'd81) ? opb : 16'd0;
  assign pcu082_start     = task_valid_in && (tgt == 8'd82);
  assign pcu082_opcode     = task_valid_in && (tgt == 8'd82) ? op  : 5'd0;
  assign pcu082_operand_a  = task_valid_in && (tgt == 8'd82) ? opa : 16'd0;
  assign pcu082_operand_b  = task_valid_in && (tgt == 8'd82) ? opb : 16'd0;
  assign pcu083_start     = task_valid_in && (tgt == 8'd83);
  assign pcu083_opcode     = task_valid_in && (tgt == 8'd83) ? op  : 5'd0;
  assign pcu083_operand_a  = task_valid_in && (tgt == 8'd83) ? opa : 16'd0;
  assign pcu083_operand_b  = task_valid_in && (tgt == 8'd83) ? opb : 16'd0;
  assign pcu084_start     = task_valid_in && (tgt == 8'd84);
  assign pcu084_opcode     = task_valid_in && (tgt == 8'd84) ? op  : 5'd0;
  assign pcu084_operand_a  = task_valid_in && (tgt == 8'd84) ? opa : 16'd0;
  assign pcu084_operand_b  = task_valid_in && (tgt == 8'd84) ? opb : 16'd0;
  assign pcu085_start     = task_valid_in && (tgt == 8'd85);
  assign pcu085_opcode     = task_valid_in && (tgt == 8'd85) ? op  : 5'd0;
  assign pcu085_operand_a  = task_valid_in && (tgt == 8'd85) ? opa : 16'd0;
  assign pcu085_operand_b  = task_valid_in && (tgt == 8'd85) ? opb : 16'd0;
  assign pcu086_start     = task_valid_in && (tgt == 8'd86);
  assign pcu086_opcode     = task_valid_in && (tgt == 8'd86) ? op  : 5'd0;
  assign pcu086_operand_a  = task_valid_in && (tgt == 8'd86) ? opa : 16'd0;
  assign pcu086_operand_b  = task_valid_in && (tgt == 8'd86) ? opb : 16'd0;
  assign pcu087_start     = task_valid_in && (tgt == 8'd87);
  assign pcu087_opcode     = task_valid_in && (tgt == 8'd87) ? op  : 5'd0;
  assign pcu087_operand_a  = task_valid_in && (tgt == 8'd87) ? opa : 16'd0;
  assign pcu087_operand_b  = task_valid_in && (tgt == 8'd87) ? opb : 16'd0;
  assign pcu088_start     = task_valid_in && (tgt == 8'd88);
  assign pcu088_opcode     = task_valid_in && (tgt == 8'd88) ? op  : 5'd0;
  assign pcu088_operand_a  = task_valid_in && (tgt == 8'd88) ? opa : 16'd0;
  assign pcu088_operand_b  = task_valid_in && (tgt == 8'd88) ? opb : 16'd0;
  assign pcu089_start     = task_valid_in && (tgt == 8'd89);
  assign pcu089_opcode     = task_valid_in && (tgt == 8'd89) ? op  : 5'd0;
  assign pcu089_operand_a  = task_valid_in && (tgt == 8'd89) ? opa : 16'd0;
  assign pcu089_operand_b  = task_valid_in && (tgt == 8'd89) ? opb : 16'd0;
  assign pcu090_start     = task_valid_in && (tgt == 8'd90);
  assign pcu090_opcode     = task_valid_in && (tgt == 8'd90) ? op  : 5'd0;
  assign pcu090_operand_a  = task_valid_in && (tgt == 8'd90) ? opa : 16'd0;
  assign pcu090_operand_b  = task_valid_in && (tgt == 8'd90) ? opb : 16'd0;
  assign pcu091_start     = task_valid_in && (tgt == 8'd91);
  assign pcu091_opcode     = task_valid_in && (tgt == 8'd91) ? op  : 5'd0;
  assign pcu091_operand_a  = task_valid_in && (tgt == 8'd91) ? opa : 16'd0;
  assign pcu091_operand_b  = task_valid_in && (tgt == 8'd91) ? opb : 16'd0;
  assign pcu092_start     = task_valid_in && (tgt == 8'd92);
  assign pcu092_opcode     = task_valid_in && (tgt == 8'd92) ? op  : 5'd0;
  assign pcu092_operand_a  = task_valid_in && (tgt == 8'd92) ? opa : 16'd0;
  assign pcu092_operand_b  = task_valid_in && (tgt == 8'd92) ? opb : 16'd0;
  assign pcu093_start     = task_valid_in && (tgt == 8'd93);
  assign pcu093_opcode     = task_valid_in && (tgt == 8'd93) ? op  : 5'd0;
  assign pcu093_operand_a  = task_valid_in && (tgt == 8'd93) ? opa : 16'd0;
  assign pcu093_operand_b  = task_valid_in && (tgt == 8'd93) ? opb : 16'd0;
  assign pcu094_start     = task_valid_in && (tgt == 8'd94);
  assign pcu094_opcode     = task_valid_in && (tgt == 8'd94) ? op  : 5'd0;
  assign pcu094_operand_a  = task_valid_in && (tgt == 8'd94) ? opa : 16'd0;
  assign pcu094_operand_b  = task_valid_in && (tgt == 8'd94) ? opb : 16'd0;
  assign pcu095_start     = task_valid_in && (tgt == 8'd95);
  assign pcu095_opcode     = task_valid_in && (tgt == 8'd95) ? op  : 5'd0;
  assign pcu095_operand_a  = task_valid_in && (tgt == 8'd95) ? opa : 16'd0;
  assign pcu095_operand_b  = task_valid_in && (tgt == 8'd95) ? opb : 16'd0;
  assign pcu096_start     = task_valid_in && (tgt == 8'd96);
  assign pcu096_opcode     = task_valid_in && (tgt == 8'd96) ? op  : 5'd0;
  assign pcu096_operand_a  = task_valid_in && (tgt == 8'd96) ? opa : 16'd0;
  assign pcu096_operand_b  = task_valid_in && (tgt == 8'd96) ? opb : 16'd0;
  assign pcu097_start     = task_valid_in && (tgt == 8'd97);
  assign pcu097_opcode     = task_valid_in && (tgt == 8'd97) ? op  : 5'd0;
  assign pcu097_operand_a  = task_valid_in && (tgt == 8'd97) ? opa : 16'd0;
  assign pcu097_operand_b  = task_valid_in && (tgt == 8'd97) ? opb : 16'd0;
  assign pcu098_start     = task_valid_in && (tgt == 8'd98);
  assign pcu098_opcode     = task_valid_in && (tgt == 8'd98) ? op  : 5'd0;
  assign pcu098_operand_a  = task_valid_in && (tgt == 8'd98) ? opa : 16'd0;
  assign pcu098_operand_b  = task_valid_in && (tgt == 8'd98) ? opb : 16'd0;
  assign pcu099_start     = task_valid_in && (tgt == 8'd99);
  assign pcu099_opcode     = task_valid_in && (tgt == 8'd99) ? op  : 5'd0;
  assign pcu099_operand_a  = task_valid_in && (tgt == 8'd99) ? opa : 16'd0;
  assign pcu099_operand_b  = task_valid_in && (tgt == 8'd99) ? opb : 16'd0;
  assign pcu100_start     = task_valid_in && (tgt == 8'd100);
  assign pcu100_opcode     = task_valid_in && (tgt == 8'd100) ? op  : 5'd0;
  assign pcu100_operand_a  = task_valid_in && (tgt == 8'd100) ? opa : 16'd0;
  assign pcu100_operand_b  = task_valid_in && (tgt == 8'd100) ? opb : 16'd0;
  assign pcu101_start     = task_valid_in && (tgt == 8'd101);
  assign pcu101_opcode     = task_valid_in && (tgt == 8'd101) ? op  : 5'd0;
  assign pcu101_operand_a  = task_valid_in && (tgt == 8'd101) ? opa : 16'd0;
  assign pcu101_operand_b  = task_valid_in && (tgt == 8'd101) ? opb : 16'd0;
  assign pcu102_start     = task_valid_in && (tgt == 8'd102);
  assign pcu102_opcode     = task_valid_in && (tgt == 8'd102) ? op  : 5'd0;
  assign pcu102_operand_a  = task_valid_in && (tgt == 8'd102) ? opa : 16'd0;
  assign pcu102_operand_b  = task_valid_in && (tgt == 8'd102) ? opb : 16'd0;
  assign pcu103_start     = task_valid_in && (tgt == 8'd103);
  assign pcu103_opcode     = task_valid_in && (tgt == 8'd103) ? op  : 5'd0;
  assign pcu103_operand_a  = task_valid_in && (tgt == 8'd103) ? opa : 16'd0;
  assign pcu103_operand_b  = task_valid_in && (tgt == 8'd103) ? opb : 16'd0;
  assign pcu104_start     = task_valid_in && (tgt == 8'd104);
  assign pcu104_opcode     = task_valid_in && (tgt == 8'd104) ? op  : 5'd0;
  assign pcu104_operand_a  = task_valid_in && (tgt == 8'd104) ? opa : 16'd0;
  assign pcu104_operand_b  = task_valid_in && (tgt == 8'd104) ? opb : 16'd0;
  assign pcu105_start     = task_valid_in && (tgt == 8'd105);
  assign pcu105_opcode     = task_valid_in && (tgt == 8'd105) ? op  : 5'd0;
  assign pcu105_operand_a  = task_valid_in && (tgt == 8'd105) ? opa : 16'd0;
  assign pcu105_operand_b  = task_valid_in && (tgt == 8'd105) ? opb : 16'd0;
  assign pcu106_start     = task_valid_in && (tgt == 8'd106);
  assign pcu106_opcode     = task_valid_in && (tgt == 8'd106) ? op  : 5'd0;
  assign pcu106_operand_a  = task_valid_in && (tgt == 8'd106) ? opa : 16'd0;
  assign pcu106_operand_b  = task_valid_in && (tgt == 8'd106) ? opb : 16'd0;
  assign pcu107_start     = task_valid_in && (tgt == 8'd107);
  assign pcu107_opcode     = task_valid_in && (tgt == 8'd107) ? op  : 5'd0;
  assign pcu107_operand_a  = task_valid_in && (tgt == 8'd107) ? opa : 16'd0;
  assign pcu107_operand_b  = task_valid_in && (tgt == 8'd107) ? opb : 16'd0;
  assign pcu108_start     = task_valid_in && (tgt == 8'd108);
  assign pcu108_opcode     = task_valid_in && (tgt == 8'd108) ? op  : 5'd0;
  assign pcu108_operand_a  = task_valid_in && (tgt == 8'd108) ? opa : 16'd0;
  assign pcu108_operand_b  = task_valid_in && (tgt == 8'd108) ? opb : 16'd0;
  assign pcu109_start     = task_valid_in && (tgt == 8'd109);
  assign pcu109_opcode     = task_valid_in && (tgt == 8'd109) ? op  : 5'd0;
  assign pcu109_operand_a  = task_valid_in && (tgt == 8'd109) ? opa : 16'd0;
  assign pcu109_operand_b  = task_valid_in && (tgt == 8'd109) ? opb : 16'd0;
  assign pcu110_start     = task_valid_in && (tgt == 8'd110);
  assign pcu110_opcode     = task_valid_in && (tgt == 8'd110) ? op  : 5'd0;
  assign pcu110_operand_a  = task_valid_in && (tgt == 8'd110) ? opa : 16'd0;
  assign pcu110_operand_b  = task_valid_in && (tgt == 8'd110) ? opb : 16'd0;
  assign pcu111_start     = task_valid_in && (tgt == 8'd111);
  assign pcu111_opcode     = task_valid_in && (tgt == 8'd111) ? op  : 5'd0;
  assign pcu111_operand_a  = task_valid_in && (tgt == 8'd111) ? opa : 16'd0;
  assign pcu111_operand_b  = task_valid_in && (tgt == 8'd111) ? opb : 16'd0;
  assign pcu112_start     = task_valid_in && (tgt == 8'd112);
  assign pcu112_opcode     = task_valid_in && (tgt == 8'd112) ? op  : 5'd0;
  assign pcu112_operand_a  = task_valid_in && (tgt == 8'd112) ? opa : 16'd0;
  assign pcu112_operand_b  = task_valid_in && (tgt == 8'd112) ? opb : 16'd0;
  assign pcu113_start     = task_valid_in && (tgt == 8'd113);
  assign pcu113_opcode     = task_valid_in && (tgt == 8'd113) ? op  : 5'd0;
  assign pcu113_operand_a  = task_valid_in && (tgt == 8'd113) ? opa : 16'd0;
  assign pcu113_operand_b  = task_valid_in && (tgt == 8'd113) ? opb : 16'd0;
  assign pcu114_start     = task_valid_in && (tgt == 8'd114);
  assign pcu114_opcode     = task_valid_in && (tgt == 8'd114) ? op  : 5'd0;
  assign pcu114_operand_a  = task_valid_in && (tgt == 8'd114) ? opa : 16'd0;
  assign pcu114_operand_b  = task_valid_in && (tgt == 8'd114) ? opb : 16'd0;
  assign pcu115_start     = task_valid_in && (tgt == 8'd115);
  assign pcu115_opcode     = task_valid_in && (tgt == 8'd115) ? op  : 5'd0;
  assign pcu115_operand_a  = task_valid_in && (tgt == 8'd115) ? opa : 16'd0;
  assign pcu115_operand_b  = task_valid_in && (tgt == 8'd115) ? opb : 16'd0;
  assign pcu116_start     = task_valid_in && (tgt == 8'd116);
  assign pcu116_opcode     = task_valid_in && (tgt == 8'd116) ? op  : 5'd0;
  assign pcu116_operand_a  = task_valid_in && (tgt == 8'd116) ? opa : 16'd0;
  assign pcu116_operand_b  = task_valid_in && (tgt == 8'd116) ? opb : 16'd0;
  assign pcu117_start     = task_valid_in && (tgt == 8'd117);
  assign pcu117_opcode     = task_valid_in && (tgt == 8'd117) ? op  : 5'd0;
  assign pcu117_operand_a  = task_valid_in && (tgt == 8'd117) ? opa : 16'd0;
  assign pcu117_operand_b  = task_valid_in && (tgt == 8'd117) ? opb : 16'd0;
  assign pcu118_start     = task_valid_in && (tgt == 8'd118);
  assign pcu118_opcode     = task_valid_in && (tgt == 8'd118) ? op  : 5'd0;
  assign pcu118_operand_a  = task_valid_in && (tgt == 8'd118) ? opa : 16'd0;
  assign pcu118_operand_b  = task_valid_in && (tgt == 8'd118) ? opb : 16'd0;
  assign pcu119_start     = task_valid_in && (tgt == 8'd119);
  assign pcu119_opcode     = task_valid_in && (tgt == 8'd119) ? op  : 5'd0;
  assign pcu119_operand_a  = task_valid_in && (tgt == 8'd119) ? opa : 16'd0;
  assign pcu119_operand_b  = task_valid_in && (tgt == 8'd119) ? opb : 16'd0;
  assign pcu120_start     = task_valid_in && (tgt == 8'd120);
  assign pcu120_opcode     = task_valid_in && (tgt == 8'd120) ? op  : 5'd0;
  assign pcu120_operand_a  = task_valid_in && (tgt == 8'd120) ? opa : 16'd0;
  assign pcu120_operand_b  = task_valid_in && (tgt == 8'd120) ? opb : 16'd0;
  assign pcu121_start     = task_valid_in && (tgt == 8'd121);
  assign pcu121_opcode     = task_valid_in && (tgt == 8'd121) ? op  : 5'd0;
  assign pcu121_operand_a  = task_valid_in && (tgt == 8'd121) ? opa : 16'd0;
  assign pcu121_operand_b  = task_valid_in && (tgt == 8'd121) ? opb : 16'd0;
  assign pcu122_start     = task_valid_in && (tgt == 8'd122);
  assign pcu122_opcode     = task_valid_in && (tgt == 8'd122) ? op  : 5'd0;
  assign pcu122_operand_a  = task_valid_in && (tgt == 8'd122) ? opa : 16'd0;
  assign pcu122_operand_b  = task_valid_in && (tgt == 8'd122) ? opb : 16'd0;
  assign pcu123_start     = task_valid_in && (tgt == 8'd123);
  assign pcu123_opcode     = task_valid_in && (tgt == 8'd123) ? op  : 5'd0;
  assign pcu123_operand_a  = task_valid_in && (tgt == 8'd123) ? opa : 16'd0;
  assign pcu123_operand_b  = task_valid_in && (tgt == 8'd123) ? opb : 16'd0;
  assign pcu124_start     = task_valid_in && (tgt == 8'd124);
  assign pcu124_opcode     = task_valid_in && (tgt == 8'd124) ? op  : 5'd0;
  assign pcu124_operand_a  = task_valid_in && (tgt == 8'd124) ? opa : 16'd0;
  assign pcu124_operand_b  = task_valid_in && (tgt == 8'd124) ? opb : 16'd0;
  assign pcu125_start     = task_valid_in && (tgt == 8'd125);
  assign pcu125_opcode     = task_valid_in && (tgt == 8'd125) ? op  : 5'd0;
  assign pcu125_operand_a  = task_valid_in && (tgt == 8'd125) ? opa : 16'd0;
  assign pcu125_operand_b  = task_valid_in && (tgt == 8'd125) ? opb : 16'd0;
  assign pcu126_start     = task_valid_in && (tgt == 8'd126);
  assign pcu126_opcode     = task_valid_in && (tgt == 8'd126) ? op  : 5'd0;
  assign pcu126_operand_a  = task_valid_in && (tgt == 8'd126) ? opa : 16'd0;
  assign pcu126_operand_b  = task_valid_in && (tgt == 8'd126) ? opb : 16'd0;
  assign pcu127_start     = task_valid_in && (tgt == 8'd127);
  assign pcu127_opcode     = task_valid_in && (tgt == 8'd127) ? op  : 5'd0;
  assign pcu127_operand_a  = task_valid_in && (tgt == 8'd127) ? opa : 16'd0;
  assign pcu127_operand_b  = task_valid_in && (tgt == 8'd127) ? opb : 16'd0;
  assign pcu128_start     = task_valid_in && (tgt == 8'd128);
  assign pcu128_opcode     = task_valid_in && (tgt == 8'd128) ? op  : 5'd0;
  assign pcu128_operand_a  = task_valid_in && (tgt == 8'd128) ? opa : 16'd0;
  assign pcu128_operand_b  = task_valid_in && (tgt == 8'd128) ? opb : 16'd0;
  assign pcu129_start     = task_valid_in && (tgt == 8'd129);
  assign pcu129_opcode     = task_valid_in && (tgt == 8'd129) ? op  : 5'd0;
  assign pcu129_operand_a  = task_valid_in && (tgt == 8'd129) ? opa : 16'd0;
  assign pcu129_operand_b  = task_valid_in && (tgt == 8'd129) ? opb : 16'd0;
  assign pcu130_start     = task_valid_in && (tgt == 8'd130);
  assign pcu130_opcode     = task_valid_in && (tgt == 8'd130) ? op  : 5'd0;
  assign pcu130_operand_a  = task_valid_in && (tgt == 8'd130) ? opa : 16'd0;
  assign pcu130_operand_b  = task_valid_in && (tgt == 8'd130) ? opb : 16'd0;
  assign pcu131_start     = task_valid_in && (tgt == 8'd131);
  assign pcu131_opcode     = task_valid_in && (tgt == 8'd131) ? op  : 5'd0;
  assign pcu131_operand_a  = task_valid_in && (tgt == 8'd131) ? opa : 16'd0;
  assign pcu131_operand_b  = task_valid_in && (tgt == 8'd131) ? opb : 16'd0;
  assign pcu132_start     = task_valid_in && (tgt == 8'd132);
  assign pcu132_opcode     = task_valid_in && (tgt == 8'd132) ? op  : 5'd0;
  assign pcu132_operand_a  = task_valid_in && (tgt == 8'd132) ? opa : 16'd0;
  assign pcu132_operand_b  = task_valid_in && (tgt == 8'd132) ? opb : 16'd0;
  assign pcu133_start     = task_valid_in && (tgt == 8'd133);
  assign pcu133_opcode     = task_valid_in && (tgt == 8'd133) ? op  : 5'd0;
  assign pcu133_operand_a  = task_valid_in && (tgt == 8'd133) ? opa : 16'd0;
  assign pcu133_operand_b  = task_valid_in && (tgt == 8'd133) ? opb : 16'd0;
  assign pcu134_start     = task_valid_in && (tgt == 8'd134);
  assign pcu134_opcode     = task_valid_in && (tgt == 8'd134) ? op  : 5'd0;
  assign pcu134_operand_a  = task_valid_in && (tgt == 8'd134) ? opa : 16'd0;
  assign pcu134_operand_b  = task_valid_in && (tgt == 8'd134) ? opb : 16'd0;
  assign pcu135_start     = task_valid_in && (tgt == 8'd135);
  assign pcu135_opcode     = task_valid_in && (tgt == 8'd135) ? op  : 5'd0;
  assign pcu135_operand_a  = task_valid_in && (tgt == 8'd135) ? opa : 16'd0;
  assign pcu135_operand_b  = task_valid_in && (tgt == 8'd135) ? opb : 16'd0;
  assign pcu136_start     = task_valid_in && (tgt == 8'd136);
  assign pcu136_opcode     = task_valid_in && (tgt == 8'd136) ? op  : 5'd0;
  assign pcu136_operand_a  = task_valid_in && (tgt == 8'd136) ? opa : 16'd0;
  assign pcu136_operand_b  = task_valid_in && (tgt == 8'd136) ? opb : 16'd0;
  assign pcu137_start     = task_valid_in && (tgt == 8'd137);
  assign pcu137_opcode     = task_valid_in && (tgt == 8'd137) ? op  : 5'd0;
  assign pcu137_operand_a  = task_valid_in && (tgt == 8'd137) ? opa : 16'd0;
  assign pcu137_operand_b  = task_valid_in && (tgt == 8'd137) ? opb : 16'd0;
  assign pcu138_start     = task_valid_in && (tgt == 8'd138);
  assign pcu138_opcode     = task_valid_in && (tgt == 8'd138) ? op  : 5'd0;
  assign pcu138_operand_a  = task_valid_in && (tgt == 8'd138) ? opa : 16'd0;
  assign pcu138_operand_b  = task_valid_in && (tgt == 8'd138) ? opb : 16'd0;
  assign pcu139_start     = task_valid_in && (tgt == 8'd139);
  assign pcu139_opcode     = task_valid_in && (tgt == 8'd139) ? op  : 5'd0;
  assign pcu139_operand_a  = task_valid_in && (tgt == 8'd139) ? opa : 16'd0;
  assign pcu139_operand_b  = task_valid_in && (tgt == 8'd139) ? opb : 16'd0;
  assign pcu140_start     = task_valid_in && (tgt == 8'd140);
  assign pcu140_opcode     = task_valid_in && (tgt == 8'd140) ? op  : 5'd0;
  assign pcu140_operand_a  = task_valid_in && (tgt == 8'd140) ? opa : 16'd0;
  assign pcu140_operand_b  = task_valid_in && (tgt == 8'd140) ? opb : 16'd0;
  assign pcu141_start     = task_valid_in && (tgt == 8'd141);
  assign pcu141_opcode     = task_valid_in && (tgt == 8'd141) ? op  : 5'd0;
  assign pcu141_operand_a  = task_valid_in && (tgt == 8'd141) ? opa : 16'd0;
  assign pcu141_operand_b  = task_valid_in && (tgt == 8'd141) ? opb : 16'd0;
  assign pcu142_start     = task_valid_in && (tgt == 8'd142);
  assign pcu142_opcode     = task_valid_in && (tgt == 8'd142) ? op  : 5'd0;
  assign pcu142_operand_a  = task_valid_in && (tgt == 8'd142) ? opa : 16'd0;
  assign pcu142_operand_b  = task_valid_in && (tgt == 8'd142) ? opb : 16'd0;
  assign pcu143_start     = task_valid_in && (tgt == 8'd143);
  assign pcu143_opcode     = task_valid_in && (tgt == 8'd143) ? op  : 5'd0;
  assign pcu143_operand_a  = task_valid_in && (tgt == 8'd143) ? opa : 16'd0;
  assign pcu143_operand_b  = task_valid_in && (tgt == 8'd143) ? opb : 16'd0;
  assign pcu144_start     = task_valid_in && (tgt == 8'd144);
  assign pcu144_opcode     = task_valid_in && (tgt == 8'd144) ? op  : 5'd0;
  assign pcu144_operand_a  = task_valid_in && (tgt == 8'd144) ? opa : 16'd0;
  assign pcu144_operand_b  = task_valid_in && (tgt == 8'd144) ? opb : 16'd0;
  assign pcu145_start     = task_valid_in && (tgt == 8'd145);
  assign pcu145_opcode     = task_valid_in && (tgt == 8'd145) ? op  : 5'd0;
  assign pcu145_operand_a  = task_valid_in && (tgt == 8'd145) ? opa : 16'd0;
  assign pcu145_operand_b  = task_valid_in && (tgt == 8'd145) ? opb : 16'd0;
  assign pcu146_start     = task_valid_in && (tgt == 8'd146);
  assign pcu146_opcode     = task_valid_in && (tgt == 8'd146) ? op  : 5'd0;
  assign pcu146_operand_a  = task_valid_in && (tgt == 8'd146) ? opa : 16'd0;
  assign pcu146_operand_b  = task_valid_in && (tgt == 8'd146) ? opb : 16'd0;
  assign pcu147_start     = task_valid_in && (tgt == 8'd147);
  assign pcu147_opcode     = task_valid_in && (tgt == 8'd147) ? op  : 5'd0;
  assign pcu147_operand_a  = task_valid_in && (tgt == 8'd147) ? opa : 16'd0;
  assign pcu147_operand_b  = task_valid_in && (tgt == 8'd147) ? opb : 16'd0;
  assign pcu148_start     = task_valid_in && (tgt == 8'd148);
  assign pcu148_opcode     = task_valid_in && (tgt == 8'd148) ? op  : 5'd0;
  assign pcu148_operand_a  = task_valid_in && (tgt == 8'd148) ? opa : 16'd0;
  assign pcu148_operand_b  = task_valid_in && (tgt == 8'd148) ? opb : 16'd0;
  assign pcu149_start     = task_valid_in && (tgt == 8'd149);
  assign pcu149_opcode     = task_valid_in && (tgt == 8'd149) ? op  : 5'd0;
  assign pcu149_operand_a  = task_valid_in && (tgt == 8'd149) ? opa : 16'd0;
  assign pcu149_operand_b  = task_valid_in && (tgt == 8'd149) ? opb : 16'd0;
  assign pcu150_start     = task_valid_in && (tgt == 8'd150);
  assign pcu150_opcode     = task_valid_in && (tgt == 8'd150) ? op  : 5'd0;
  assign pcu150_operand_a  = task_valid_in && (tgt == 8'd150) ? opa : 16'd0;
  assign pcu150_operand_b  = task_valid_in && (tgt == 8'd150) ? opb : 16'd0;
  assign pcu151_start     = task_valid_in && (tgt == 8'd151);
  assign pcu151_opcode     = task_valid_in && (tgt == 8'd151) ? op  : 5'd0;
  assign pcu151_operand_a  = task_valid_in && (tgt == 8'd151) ? opa : 16'd0;
  assign pcu151_operand_b  = task_valid_in && (tgt == 8'd151) ? opb : 16'd0;
  assign pcu152_start     = task_valid_in && (tgt == 8'd152);
  assign pcu152_opcode     = task_valid_in && (tgt == 8'd152) ? op  : 5'd0;
  assign pcu152_operand_a  = task_valid_in && (tgt == 8'd152) ? opa : 16'd0;
  assign pcu152_operand_b  = task_valid_in && (tgt == 8'd152) ? opb : 16'd0;
  assign pcu153_start     = task_valid_in && (tgt == 8'd153);
  assign pcu153_opcode     = task_valid_in && (tgt == 8'd153) ? op  : 5'd0;
  assign pcu153_operand_a  = task_valid_in && (tgt == 8'd153) ? opa : 16'd0;
  assign pcu153_operand_b  = task_valid_in && (tgt == 8'd153) ? opb : 16'd0;
  assign pcu154_start     = task_valid_in && (tgt == 8'd154);
  assign pcu154_opcode     = task_valid_in && (tgt == 8'd154) ? op  : 5'd0;
  assign pcu154_operand_a  = task_valid_in && (tgt == 8'd154) ? opa : 16'd0;
  assign pcu154_operand_b  = task_valid_in && (tgt == 8'd154) ? opb : 16'd0;
  assign pcu155_start     = task_valid_in && (tgt == 8'd155);
  assign pcu155_opcode     = task_valid_in && (tgt == 8'd155) ? op  : 5'd0;
  assign pcu155_operand_a  = task_valid_in && (tgt == 8'd155) ? opa : 16'd0;
  assign pcu155_operand_b  = task_valid_in && (tgt == 8'd155) ? opb : 16'd0;
  assign pcu156_start     = task_valid_in && (tgt == 8'd156);
  assign pcu156_opcode     = task_valid_in && (tgt == 8'd156) ? op  : 5'd0;
  assign pcu156_operand_a  = task_valid_in && (tgt == 8'd156) ? opa : 16'd0;
  assign pcu156_operand_b  = task_valid_in && (tgt == 8'd156) ? opb : 16'd0;
  assign pcu157_start     = task_valid_in && (tgt == 8'd157);
  assign pcu157_opcode     = task_valid_in && (tgt == 8'd157) ? op  : 5'd0;
  assign pcu157_operand_a  = task_valid_in && (tgt == 8'd157) ? opa : 16'd0;
  assign pcu157_operand_b  = task_valid_in && (tgt == 8'd157) ? opb : 16'd0;
  assign pcu158_start     = task_valid_in && (tgt == 8'd158);
  assign pcu158_opcode     = task_valid_in && (tgt == 8'd158) ? op  : 5'd0;
  assign pcu158_operand_a  = task_valid_in && (tgt == 8'd158) ? opa : 16'd0;
  assign pcu158_operand_b  = task_valid_in && (tgt == 8'd158) ? opb : 16'd0;
  assign pcu159_start     = task_valid_in && (tgt == 8'd159);
  assign pcu159_opcode     = task_valid_in && (tgt == 8'd159) ? op  : 5'd0;
  assign pcu159_operand_a  = task_valid_in && (tgt == 8'd159) ? opa : 16'd0;
  assign pcu159_operand_b  = task_valid_in && (tgt == 8'd159) ? opb : 16'd0;
  assign pcu160_start     = task_valid_in && (tgt == 8'd160);
  assign pcu160_opcode     = task_valid_in && (tgt == 8'd160) ? op  : 5'd0;
  assign pcu160_operand_a  = task_valid_in && (tgt == 8'd160) ? opa : 16'd0;
  assign pcu160_operand_b  = task_valid_in && (tgt == 8'd160) ? opb : 16'd0;
  assign pcu161_start     = task_valid_in && (tgt == 8'd161);
  assign pcu161_opcode     = task_valid_in && (tgt == 8'd161) ? op  : 5'd0;
  assign pcu161_operand_a  = task_valid_in && (tgt == 8'd161) ? opa : 16'd0;
  assign pcu161_operand_b  = task_valid_in && (tgt == 8'd161) ? opb : 16'd0;
  assign pcu162_start     = task_valid_in && (tgt == 8'd162);
  assign pcu162_opcode     = task_valid_in && (tgt == 8'd162) ? op  : 5'd0;
  assign pcu162_operand_a  = task_valid_in && (tgt == 8'd162) ? opa : 16'd0;
  assign pcu162_operand_b  = task_valid_in && (tgt == 8'd162) ? opb : 16'd0;
  assign pcu163_start     = task_valid_in && (tgt == 8'd163);
  assign pcu163_opcode     = task_valid_in && (tgt == 8'd163) ? op  : 5'd0;
  assign pcu163_operand_a  = task_valid_in && (tgt == 8'd163) ? opa : 16'd0;
  assign pcu163_operand_b  = task_valid_in && (tgt == 8'd163) ? opb : 16'd0;
  assign pcu164_start     = task_valid_in && (tgt == 8'd164);
  assign pcu164_opcode     = task_valid_in && (tgt == 8'd164) ? op  : 5'd0;
  assign pcu164_operand_a  = task_valid_in && (tgt == 8'd164) ? opa : 16'd0;
  assign pcu164_operand_b  = task_valid_in && (tgt == 8'd164) ? opb : 16'd0;
  assign pcu165_start     = task_valid_in && (tgt == 8'd165);
  assign pcu165_opcode     = task_valid_in && (tgt == 8'd165) ? op  : 5'd0;
  assign pcu165_operand_a  = task_valid_in && (tgt == 8'd165) ? opa : 16'd0;
  assign pcu165_operand_b  = task_valid_in && (tgt == 8'd165) ? opb : 16'd0;
  assign pcu166_start     = task_valid_in && (tgt == 8'd166);
  assign pcu166_opcode     = task_valid_in && (tgt == 8'd166) ? op  : 5'd0;
  assign pcu166_operand_a  = task_valid_in && (tgt == 8'd166) ? opa : 16'd0;
  assign pcu166_operand_b  = task_valid_in && (tgt == 8'd166) ? opb : 16'd0;
  assign pcu167_start     = task_valid_in && (tgt == 8'd167);
  assign pcu167_opcode     = task_valid_in && (tgt == 8'd167) ? op  : 5'd0;
  assign pcu167_operand_a  = task_valid_in && (tgt == 8'd167) ? opa : 16'd0;
  assign pcu167_operand_b  = task_valid_in && (tgt == 8'd167) ? opb : 16'd0;
  assign pcu168_start     = task_valid_in && (tgt == 8'd168);
  assign pcu168_opcode     = task_valid_in && (tgt == 8'd168) ? op  : 5'd0;
  assign pcu168_operand_a  = task_valid_in && (tgt == 8'd168) ? opa : 16'd0;
  assign pcu168_operand_b  = task_valid_in && (tgt == 8'd168) ? opb : 16'd0;
  assign pcu169_start     = task_valid_in && (tgt == 8'd169);
  assign pcu169_opcode     = task_valid_in && (tgt == 8'd169) ? op  : 5'd0;
  assign pcu169_operand_a  = task_valid_in && (tgt == 8'd169) ? opa : 16'd0;
  assign pcu169_operand_b  = task_valid_in && (tgt == 8'd169) ? opb : 16'd0;
  assign pcu170_start     = task_valid_in && (tgt == 8'd170);
  assign pcu170_opcode     = task_valid_in && (tgt == 8'd170) ? op  : 5'd0;
  assign pcu170_operand_a  = task_valid_in && (tgt == 8'd170) ? opa : 16'd0;
  assign pcu170_operand_b  = task_valid_in && (tgt == 8'd170) ? opb : 16'd0;
  assign pcu171_start     = task_valid_in && (tgt == 8'd171);
  assign pcu171_opcode     = task_valid_in && (tgt == 8'd171) ? op  : 5'd0;
  assign pcu171_operand_a  = task_valid_in && (tgt == 8'd171) ? opa : 16'd0;
  assign pcu171_operand_b  = task_valid_in && (tgt == 8'd171) ? opb : 16'd0;
  assign pcu172_start     = task_valid_in && (tgt == 8'd172);
  assign pcu172_opcode     = task_valid_in && (tgt == 8'd172) ? op  : 5'd0;
  assign pcu172_operand_a  = task_valid_in && (tgt == 8'd172) ? opa : 16'd0;
  assign pcu172_operand_b  = task_valid_in && (tgt == 8'd172) ? opb : 16'd0;
  assign pcu173_start     = task_valid_in && (tgt == 8'd173);
  assign pcu173_opcode     = task_valid_in && (tgt == 8'd173) ? op  : 5'd0;
  assign pcu173_operand_a  = task_valid_in && (tgt == 8'd173) ? opa : 16'd0;
  assign pcu173_operand_b  = task_valid_in && (tgt == 8'd173) ? opb : 16'd0;
  assign pcu174_start     = task_valid_in && (tgt == 8'd174);
  assign pcu174_opcode     = task_valid_in && (tgt == 8'd174) ? op  : 5'd0;
  assign pcu174_operand_a  = task_valid_in && (tgt == 8'd174) ? opa : 16'd0;
  assign pcu174_operand_b  = task_valid_in && (tgt == 8'd174) ? opb : 16'd0;
  assign pcu175_start     = task_valid_in && (tgt == 8'd175);
  assign pcu175_opcode     = task_valid_in && (tgt == 8'd175) ? op  : 5'd0;
  assign pcu175_operand_a  = task_valid_in && (tgt == 8'd175) ? opa : 16'd0;
  assign pcu175_operand_b  = task_valid_in && (tgt == 8'd175) ? opb : 16'd0;
  assign pcu176_start     = task_valid_in && (tgt == 8'd176);
  assign pcu176_opcode     = task_valid_in && (tgt == 8'd176) ? op  : 5'd0;
  assign pcu176_operand_a  = task_valid_in && (tgt == 8'd176) ? opa : 16'd0;
  assign pcu176_operand_b  = task_valid_in && (tgt == 8'd176) ? opb : 16'd0;
  assign pcu177_start     = task_valid_in && (tgt == 8'd177);
  assign pcu177_opcode     = task_valid_in && (tgt == 8'd177) ? op  : 5'd0;
  assign pcu177_operand_a  = task_valid_in && (tgt == 8'd177) ? opa : 16'd0;
  assign pcu177_operand_b  = task_valid_in && (tgt == 8'd177) ? opb : 16'd0;
  assign pcu178_start     = task_valid_in && (tgt == 8'd178);
  assign pcu178_opcode     = task_valid_in && (tgt == 8'd178) ? op  : 5'd0;
  assign pcu178_operand_a  = task_valid_in && (tgt == 8'd178) ? opa : 16'd0;
  assign pcu178_operand_b  = task_valid_in && (tgt == 8'd178) ? opb : 16'd0;
  assign pcu179_start     = task_valid_in && (tgt == 8'd179);
  assign pcu179_opcode     = task_valid_in && (tgt == 8'd179) ? op  : 5'd0;
  assign pcu179_operand_a  = task_valid_in && (tgt == 8'd179) ? opa : 16'd0;
  assign pcu179_operand_b  = task_valid_in && (tgt == 8'd179) ? opb : 16'd0;
  assign pcu180_start     = task_valid_in && (tgt == 8'd180);
  assign pcu180_opcode     = task_valid_in && (tgt == 8'd180) ? op  : 5'd0;
  assign pcu180_operand_a  = task_valid_in && (tgt == 8'd180) ? opa : 16'd0;
  assign pcu180_operand_b  = task_valid_in && (tgt == 8'd180) ? opb : 16'd0;
  assign pcu181_start     = task_valid_in && (tgt == 8'd181);
  assign pcu181_opcode     = task_valid_in && (tgt == 8'd181) ? op  : 5'd0;
  assign pcu181_operand_a  = task_valid_in && (tgt == 8'd181) ? opa : 16'd0;
  assign pcu181_operand_b  = task_valid_in && (tgt == 8'd181) ? opb : 16'd0;
  assign pcu182_start     = task_valid_in && (tgt == 8'd182);
  assign pcu182_opcode     = task_valid_in && (tgt == 8'd182) ? op  : 5'd0;
  assign pcu182_operand_a  = task_valid_in && (tgt == 8'd182) ? opa : 16'd0;
  assign pcu182_operand_b  = task_valid_in && (tgt == 8'd182) ? opb : 16'd0;
  assign pcu183_start     = task_valid_in && (tgt == 8'd183);
  assign pcu183_opcode     = task_valid_in && (tgt == 8'd183) ? op  : 5'd0;
  assign pcu183_operand_a  = task_valid_in && (tgt == 8'd183) ? opa : 16'd0;
  assign pcu183_operand_b  = task_valid_in && (tgt == 8'd183) ? opb : 16'd0;
  assign pcu184_start     = task_valid_in && (tgt == 8'd184);
  assign pcu184_opcode     = task_valid_in && (tgt == 8'd184) ? op  : 5'd0;
  assign pcu184_operand_a  = task_valid_in && (tgt == 8'd184) ? opa : 16'd0;
  assign pcu184_operand_b  = task_valid_in && (tgt == 8'd184) ? opb : 16'd0;
  assign pcu185_start     = task_valid_in && (tgt == 8'd185);
  assign pcu185_opcode     = task_valid_in && (tgt == 8'd185) ? op  : 5'd0;
  assign pcu185_operand_a  = task_valid_in && (tgt == 8'd185) ? opa : 16'd0;
  assign pcu185_operand_b  = task_valid_in && (tgt == 8'd185) ? opb : 16'd0;
  assign pcu186_start     = task_valid_in && (tgt == 8'd186);
  assign pcu186_opcode     = task_valid_in && (tgt == 8'd186) ? op  : 5'd0;
  assign pcu186_operand_a  = task_valid_in && (tgt == 8'd186) ? opa : 16'd0;
  assign pcu186_operand_b  = task_valid_in && (tgt == 8'd186) ? opb : 16'd0;
  assign pcu187_start     = task_valid_in && (tgt == 8'd187);
  assign pcu187_opcode     = task_valid_in && (tgt == 8'd187) ? op  : 5'd0;
  assign pcu187_operand_a  = task_valid_in && (tgt == 8'd187) ? opa : 16'd0;
  assign pcu187_operand_b  = task_valid_in && (tgt == 8'd187) ? opb : 16'd0;
  assign pcu188_start     = task_valid_in && (tgt == 8'd188);
  assign pcu188_opcode     = task_valid_in && (tgt == 8'd188) ? op  : 5'd0;
  assign pcu188_operand_a  = task_valid_in && (tgt == 8'd188) ? opa : 16'd0;
  assign pcu188_operand_b  = task_valid_in && (tgt == 8'd188) ? opb : 16'd0;
  assign pcu189_start     = task_valid_in && (tgt == 8'd189);
  assign pcu189_opcode     = task_valid_in && (tgt == 8'd189) ? op  : 5'd0;
  assign pcu189_operand_a  = task_valid_in && (tgt == 8'd189) ? opa : 16'd0;
  assign pcu189_operand_b  = task_valid_in && (tgt == 8'd189) ? opb : 16'd0;
  assign pcu190_start     = task_valid_in && (tgt == 8'd190);
  assign pcu190_opcode     = task_valid_in && (tgt == 8'd190) ? op  : 5'd0;
  assign pcu190_operand_a  = task_valid_in && (tgt == 8'd190) ? opa : 16'd0;
  assign pcu190_operand_b  = task_valid_in && (tgt == 8'd190) ? opb : 16'd0;
  assign pcu191_start     = task_valid_in && (tgt == 8'd191);
  assign pcu191_opcode     = task_valid_in && (tgt == 8'd191) ? op  : 5'd0;
  assign pcu191_operand_a  = task_valid_in && (tgt == 8'd191) ? opa : 16'd0;
  assign pcu191_operand_b  = task_valid_in && (tgt == 8'd191) ? opb : 16'd0;
  assign pcu192_start     = task_valid_in && (tgt == 8'd192);
  assign pcu192_opcode     = task_valid_in && (tgt == 8'd192) ? op  : 5'd0;
  assign pcu192_operand_a  = task_valid_in && (tgt == 8'd192) ? opa : 16'd0;
  assign pcu192_operand_b  = task_valid_in && (tgt == 8'd192) ? opb : 16'd0;
  assign pcu193_start     = task_valid_in && (tgt == 8'd193);
  assign pcu193_opcode     = task_valid_in && (tgt == 8'd193) ? op  : 5'd0;
  assign pcu193_operand_a  = task_valid_in && (tgt == 8'd193) ? opa : 16'd0;
  assign pcu193_operand_b  = task_valid_in && (tgt == 8'd193) ? opb : 16'd0;
  assign pcu194_start     = task_valid_in && (tgt == 8'd194);
  assign pcu194_opcode     = task_valid_in && (tgt == 8'd194) ? op  : 5'd0;
  assign pcu194_operand_a  = task_valid_in && (tgt == 8'd194) ? opa : 16'd0;
  assign pcu194_operand_b  = task_valid_in && (tgt == 8'd194) ? opb : 16'd0;
  assign pcu195_start     = task_valid_in && (tgt == 8'd195);
  assign pcu195_opcode     = task_valid_in && (tgt == 8'd195) ? op  : 5'd0;
  assign pcu195_operand_a  = task_valid_in && (tgt == 8'd195) ? opa : 16'd0;
  assign pcu195_operand_b  = task_valid_in && (tgt == 8'd195) ? opb : 16'd0;
  assign pcu196_start     = task_valid_in && (tgt == 8'd196);
  assign pcu196_opcode     = task_valid_in && (tgt == 8'd196) ? op  : 5'd0;
  assign pcu196_operand_a  = task_valid_in && (tgt == 8'd196) ? opa : 16'd0;
  assign pcu196_operand_b  = task_valid_in && (tgt == 8'd196) ? opb : 16'd0;
  assign pcu197_start     = task_valid_in && (tgt == 8'd197);
  assign pcu197_opcode     = task_valid_in && (tgt == 8'd197) ? op  : 5'd0;
  assign pcu197_operand_a  = task_valid_in && (tgt == 8'd197) ? opa : 16'd0;
  assign pcu197_operand_b  = task_valid_in && (tgt == 8'd197) ? opb : 16'd0;
  assign pcu198_start     = task_valid_in && (tgt == 8'd198);
  assign pcu198_opcode     = task_valid_in && (tgt == 8'd198) ? op  : 5'd0;
  assign pcu198_operand_a  = task_valid_in && (tgt == 8'd198) ? opa : 16'd0;
  assign pcu198_operand_b  = task_valid_in && (tgt == 8'd198) ? opb : 16'd0;
  assign pcu199_start     = task_valid_in && (tgt == 8'd199);
  assign pcu199_opcode     = task_valid_in && (tgt == 8'd199) ? op  : 5'd0;
  assign pcu199_operand_a  = task_valid_in && (tgt == 8'd199) ? opa : 16'd0;
  assign pcu199_operand_b  = task_valid_in && (tgt == 8'd199) ? opb : 16'd0;
  assign pcu200_start     = task_valid_in && (tgt == 8'd200);
  assign pcu200_opcode     = task_valid_in && (tgt == 8'd200) ? op  : 5'd0;
  assign pcu200_operand_a  = task_valid_in && (tgt == 8'd200) ? opa : 16'd0;
  assign pcu200_operand_b  = task_valid_in && (tgt == 8'd200) ? opb : 16'd0;
  assign pcu201_start     = task_valid_in && (tgt == 8'd201);
  assign pcu201_opcode     = task_valid_in && (tgt == 8'd201) ? op  : 5'd0;
  assign pcu201_operand_a  = task_valid_in && (tgt == 8'd201) ? opa : 16'd0;
  assign pcu201_operand_b  = task_valid_in && (tgt == 8'd201) ? opb : 16'd0;
  assign pcu202_start     = task_valid_in && (tgt == 8'd202);
  assign pcu202_opcode     = task_valid_in && (tgt == 8'd202) ? op  : 5'd0;
  assign pcu202_operand_a  = task_valid_in && (tgt == 8'd202) ? opa : 16'd0;
  assign pcu202_operand_b  = task_valid_in && (tgt == 8'd202) ? opb : 16'd0;
  assign pcu203_start     = task_valid_in && (tgt == 8'd203);
  assign pcu203_opcode     = task_valid_in && (tgt == 8'd203) ? op  : 5'd0;
  assign pcu203_operand_a  = task_valid_in && (tgt == 8'd203) ? opa : 16'd0;
  assign pcu203_operand_b  = task_valid_in && (tgt == 8'd203) ? opb : 16'd0;
  assign pcu204_start     = task_valid_in && (tgt == 8'd204);
  assign pcu204_opcode     = task_valid_in && (tgt == 8'd204) ? op  : 5'd0;
  assign pcu204_operand_a  = task_valid_in && (tgt == 8'd204) ? opa : 16'd0;
  assign pcu204_operand_b  = task_valid_in && (tgt == 8'd204) ? opb : 16'd0;
  assign pcu205_start     = task_valid_in && (tgt == 8'd205);
  assign pcu205_opcode     = task_valid_in && (tgt == 8'd205) ? op  : 5'd0;
  assign pcu205_operand_a  = task_valid_in && (tgt == 8'd205) ? opa : 16'd0;
  assign pcu205_operand_b  = task_valid_in && (tgt == 8'd205) ? opb : 16'd0;
  assign pcu206_start     = task_valid_in && (tgt == 8'd206);
  assign pcu206_opcode     = task_valid_in && (tgt == 8'd206) ? op  : 5'd0;
  assign pcu206_operand_a  = task_valid_in && (tgt == 8'd206) ? opa : 16'd0;
  assign pcu206_operand_b  = task_valid_in && (tgt == 8'd206) ? opb : 16'd0;
  assign pcu207_start     = task_valid_in && (tgt == 8'd207);
  assign pcu207_opcode     = task_valid_in && (tgt == 8'd207) ? op  : 5'd0;
  assign pcu207_operand_a  = task_valid_in && (tgt == 8'd207) ? opa : 16'd0;
  assign pcu207_operand_b  = task_valid_in && (tgt == 8'd207) ? opb : 16'd0;
  assign pcu208_start     = task_valid_in && (tgt == 8'd208);
  assign pcu208_opcode     = task_valid_in && (tgt == 8'd208) ? op  : 5'd0;
  assign pcu208_operand_a  = task_valid_in && (tgt == 8'd208) ? opa : 16'd0;
  assign pcu208_operand_b  = task_valid_in && (tgt == 8'd208) ? opb : 16'd0;
  assign pcu209_start     = task_valid_in && (tgt == 8'd209);
  assign pcu209_opcode     = task_valid_in && (tgt == 8'd209) ? op  : 5'd0;
  assign pcu209_operand_a  = task_valid_in && (tgt == 8'd209) ? opa : 16'd0;
  assign pcu209_operand_b  = task_valid_in && (tgt == 8'd209) ? opb : 16'd0;
  assign pcu210_start     = task_valid_in && (tgt == 8'd210);
  assign pcu210_opcode     = task_valid_in && (tgt == 8'd210) ? op  : 5'd0;
  assign pcu210_operand_a  = task_valid_in && (tgt == 8'd210) ? opa : 16'd0;
  assign pcu210_operand_b  = task_valid_in && (tgt == 8'd210) ? opb : 16'd0;
  assign pcu211_start     = task_valid_in && (tgt == 8'd211);
  assign pcu211_opcode     = task_valid_in && (tgt == 8'd211) ? op  : 5'd0;
  assign pcu211_operand_a  = task_valid_in && (tgt == 8'd211) ? opa : 16'd0;
  assign pcu211_operand_b  = task_valid_in && (tgt == 8'd211) ? opb : 16'd0;
  assign pcu212_start     = task_valid_in && (tgt == 8'd212);
  assign pcu212_opcode     = task_valid_in && (tgt == 8'd212) ? op  : 5'd0;
  assign pcu212_operand_a  = task_valid_in && (tgt == 8'd212) ? opa : 16'd0;
  assign pcu212_operand_b  = task_valid_in && (tgt == 8'd212) ? opb : 16'd0;
  assign pcu213_start     = task_valid_in && (tgt == 8'd213);
  assign pcu213_opcode     = task_valid_in && (tgt == 8'd213) ? op  : 5'd0;
  assign pcu213_operand_a  = task_valid_in && (tgt == 8'd213) ? opa : 16'd0;
  assign pcu213_operand_b  = task_valid_in && (tgt == 8'd213) ? opb : 16'd0;
  assign pcu214_start     = task_valid_in && (tgt == 8'd214);
  assign pcu214_opcode     = task_valid_in && (tgt == 8'd214) ? op  : 5'd0;
  assign pcu214_operand_a  = task_valid_in && (tgt == 8'd214) ? opa : 16'd0;
  assign pcu214_operand_b  = task_valid_in && (tgt == 8'd214) ? opb : 16'd0;
  assign pcu215_start     = task_valid_in && (tgt == 8'd215);
  assign pcu215_opcode     = task_valid_in && (tgt == 8'd215) ? op  : 5'd0;
  assign pcu215_operand_a  = task_valid_in && (tgt == 8'd215) ? opa : 16'd0;
  assign pcu215_operand_b  = task_valid_in && (tgt == 8'd215) ? opb : 16'd0;
  assign pcu216_start     = task_valid_in && (tgt == 8'd216);
  assign pcu216_opcode     = task_valid_in && (tgt == 8'd216) ? op  : 5'd0;
  assign pcu216_operand_a  = task_valid_in && (tgt == 8'd216) ? opa : 16'd0;
  assign pcu216_operand_b  = task_valid_in && (tgt == 8'd216) ? opb : 16'd0;
  assign pcu217_start     = task_valid_in && (tgt == 8'd217);
  assign pcu217_opcode     = task_valid_in && (tgt == 8'd217) ? op  : 5'd0;
  assign pcu217_operand_a  = task_valid_in && (tgt == 8'd217) ? opa : 16'd0;
  assign pcu217_operand_b  = task_valid_in && (tgt == 8'd217) ? opb : 16'd0;
  assign pcu218_start     = task_valid_in && (tgt == 8'd218);
  assign pcu218_opcode     = task_valid_in && (tgt == 8'd218) ? op  : 5'd0;
  assign pcu218_operand_a  = task_valid_in && (tgt == 8'd218) ? opa : 16'd0;
  assign pcu218_operand_b  = task_valid_in && (tgt == 8'd218) ? opb : 16'd0;
  assign pcu219_start     = task_valid_in && (tgt == 8'd219);
  assign pcu219_opcode     = task_valid_in && (tgt == 8'd219) ? op  : 5'd0;
  assign pcu219_operand_a  = task_valid_in && (tgt == 8'd219) ? opa : 16'd0;
  assign pcu219_operand_b  = task_valid_in && (tgt == 8'd219) ? opb : 16'd0;
  assign pcu220_start     = task_valid_in && (tgt == 8'd220);
  assign pcu220_opcode     = task_valid_in && (tgt == 8'd220) ? op  : 5'd0;
  assign pcu220_operand_a  = task_valid_in && (tgt == 8'd220) ? opa : 16'd0;
  assign pcu220_operand_b  = task_valid_in && (tgt == 8'd220) ? opb : 16'd0;
  assign pcu221_start     = task_valid_in && (tgt == 8'd221);
  assign pcu221_opcode     = task_valid_in && (tgt == 8'd221) ? op  : 5'd0;
  assign pcu221_operand_a  = task_valid_in && (tgt == 8'd221) ? opa : 16'd0;
  assign pcu221_operand_b  = task_valid_in && (tgt == 8'd221) ? opb : 16'd0;
  assign pcu222_start     = task_valid_in && (tgt == 8'd222);
  assign pcu222_opcode     = task_valid_in && (tgt == 8'd222) ? op  : 5'd0;
  assign pcu222_operand_a  = task_valid_in && (tgt == 8'd222) ? opa : 16'd0;
  assign pcu222_operand_b  = task_valid_in && (tgt == 8'd222) ? opb : 16'd0;
  assign pcu223_start     = task_valid_in && (tgt == 8'd223);
  assign pcu223_opcode     = task_valid_in && (tgt == 8'd223) ? op  : 5'd0;
  assign pcu223_operand_a  = task_valid_in && (tgt == 8'd223) ? opa : 16'd0;
  assign pcu223_operand_b  = task_valid_in && (tgt == 8'd223) ? opb : 16'd0;
  assign pcu224_start     = task_valid_in && (tgt == 8'd224);
  assign pcu224_opcode     = task_valid_in && (tgt == 8'd224) ? op  : 5'd0;
  assign pcu224_operand_a  = task_valid_in && (tgt == 8'd224) ? opa : 16'd0;
  assign pcu224_operand_b  = task_valid_in && (tgt == 8'd224) ? opb : 16'd0;
  assign pcu225_start     = task_valid_in && (tgt == 8'd225);
  assign pcu225_opcode     = task_valid_in && (tgt == 8'd225) ? op  : 5'd0;
  assign pcu225_operand_a  = task_valid_in && (tgt == 8'd225) ? opa : 16'd0;
  assign pcu225_operand_b  = task_valid_in && (tgt == 8'd225) ? opb : 16'd0;
  assign pcu226_start     = task_valid_in && (tgt == 8'd226);
  assign pcu226_opcode     = task_valid_in && (tgt == 8'd226) ? op  : 5'd0;
  assign pcu226_operand_a  = task_valid_in && (tgt == 8'd226) ? opa : 16'd0;
  assign pcu226_operand_b  = task_valid_in && (tgt == 8'd226) ? opb : 16'd0;
  assign pcu227_start     = task_valid_in && (tgt == 8'd227);
  assign pcu227_opcode     = task_valid_in && (tgt == 8'd227) ? op  : 5'd0;
  assign pcu227_operand_a  = task_valid_in && (tgt == 8'd227) ? opa : 16'd0;
  assign pcu227_operand_b  = task_valid_in && (tgt == 8'd227) ? opb : 16'd0;
  assign pcu228_start     = task_valid_in && (tgt == 8'd228);
  assign pcu228_opcode     = task_valid_in && (tgt == 8'd228) ? op  : 5'd0;
  assign pcu228_operand_a  = task_valid_in && (tgt == 8'd228) ? opa : 16'd0;
  assign pcu228_operand_b  = task_valid_in && (tgt == 8'd228) ? opb : 16'd0;
  assign pcu229_start     = task_valid_in && (tgt == 8'd229);
  assign pcu229_opcode     = task_valid_in && (tgt == 8'd229) ? op  : 5'd0;
  assign pcu229_operand_a  = task_valid_in && (tgt == 8'd229) ? opa : 16'd0;
  assign pcu229_operand_b  = task_valid_in && (tgt == 8'd229) ? opb : 16'd0;
  assign pcu230_start     = task_valid_in && (tgt == 8'd230);
  assign pcu230_opcode     = task_valid_in && (tgt == 8'd230) ? op  : 5'd0;
  assign pcu230_operand_a  = task_valid_in && (tgt == 8'd230) ? opa : 16'd0;
  assign pcu230_operand_b  = task_valid_in && (tgt == 8'd230) ? opb : 16'd0;
  assign pcu231_start     = task_valid_in && (tgt == 8'd231);
  assign pcu231_opcode     = task_valid_in && (tgt == 8'd231) ? op  : 5'd0;
  assign pcu231_operand_a  = task_valid_in && (tgt == 8'd231) ? opa : 16'd0;
  assign pcu231_operand_b  = task_valid_in && (tgt == 8'd231) ? opb : 16'd0;
  assign pcu232_start     = task_valid_in && (tgt == 8'd232);
  assign pcu232_opcode     = task_valid_in && (tgt == 8'd232) ? op  : 5'd0;
  assign pcu232_operand_a  = task_valid_in && (tgt == 8'd232) ? opa : 16'd0;
  assign pcu232_operand_b  = task_valid_in && (tgt == 8'd232) ? opb : 16'd0;
  assign pcu233_start     = task_valid_in && (tgt == 8'd233);
  assign pcu233_opcode     = task_valid_in && (tgt == 8'd233) ? op  : 5'd0;
  assign pcu233_operand_a  = task_valid_in && (tgt == 8'd233) ? opa : 16'd0;
  assign pcu233_operand_b  = task_valid_in && (tgt == 8'd233) ? opb : 16'd0;
  assign pcu234_start     = task_valid_in && (tgt == 8'd234);
  assign pcu234_opcode     = task_valid_in && (tgt == 8'd234) ? op  : 5'd0;
  assign pcu234_operand_a  = task_valid_in && (tgt == 8'd234) ? opa : 16'd0;
  assign pcu234_operand_b  = task_valid_in && (tgt == 8'd234) ? opb : 16'd0;
  assign pcu235_start     = task_valid_in && (tgt == 8'd235);
  assign pcu235_opcode     = task_valid_in && (tgt == 8'd235) ? op  : 5'd0;
  assign pcu235_operand_a  = task_valid_in && (tgt == 8'd235) ? opa : 16'd0;
  assign pcu235_operand_b  = task_valid_in && (tgt == 8'd235) ? opb : 16'd0;
  assign pcu236_start     = task_valid_in && (tgt == 8'd236);
  assign pcu236_opcode     = task_valid_in && (tgt == 8'd236) ? op  : 5'd0;
  assign pcu236_operand_a  = task_valid_in && (tgt == 8'd236) ? opa : 16'd0;
  assign pcu236_operand_b  = task_valid_in && (tgt == 8'd236) ? opb : 16'd0;
  assign pcu237_start     = task_valid_in && (tgt == 8'd237);
  assign pcu237_opcode     = task_valid_in && (tgt == 8'd237) ? op  : 5'd0;
  assign pcu237_operand_a  = task_valid_in && (tgt == 8'd237) ? opa : 16'd0;
  assign pcu237_operand_b  = task_valid_in && (tgt == 8'd237) ? opb : 16'd0;
  assign pcu238_start     = task_valid_in && (tgt == 8'd238);
  assign pcu238_opcode     = task_valid_in && (tgt == 8'd238) ? op  : 5'd0;
  assign pcu238_operand_a  = task_valid_in && (tgt == 8'd238) ? opa : 16'd0;
  assign pcu238_operand_b  = task_valid_in && (tgt == 8'd238) ? opb : 16'd0;
  assign pcu239_start     = task_valid_in && (tgt == 8'd239);
  assign pcu239_opcode     = task_valid_in && (tgt == 8'd239) ? op  : 5'd0;
  assign pcu239_operand_a  = task_valid_in && (tgt == 8'd239) ? opa : 16'd0;
  assign pcu239_operand_b  = task_valid_in && (tgt == 8'd239) ? opb : 16'd0;
  assign pcu240_start     = task_valid_in && (tgt == 8'd240);
  assign pcu240_opcode     = task_valid_in && (tgt == 8'd240) ? op  : 5'd0;
  assign pcu240_operand_a  = task_valid_in && (tgt == 8'd240) ? opa : 16'd0;
  assign pcu240_operand_b  = task_valid_in && (tgt == 8'd240) ? opb : 16'd0;
  assign pcu241_start     = task_valid_in && (tgt == 8'd241);
  assign pcu241_opcode     = task_valid_in && (tgt == 8'd241) ? op  : 5'd0;
  assign pcu241_operand_a  = task_valid_in && (tgt == 8'd241) ? opa : 16'd0;
  assign pcu241_operand_b  = task_valid_in && (tgt == 8'd241) ? opb : 16'd0;
  assign pcu242_start     = task_valid_in && (tgt == 8'd242);
  assign pcu242_opcode     = task_valid_in && (tgt == 8'd242) ? op  : 5'd0;
  assign pcu242_operand_a  = task_valid_in && (tgt == 8'd242) ? opa : 16'd0;
  assign pcu242_operand_b  = task_valid_in && (tgt == 8'd242) ? opb : 16'd0;
  assign pcu243_start     = task_valid_in && (tgt == 8'd243);
  assign pcu243_opcode     = task_valid_in && (tgt == 8'd243) ? op  : 5'd0;
  assign pcu243_operand_a  = task_valid_in && (tgt == 8'd243) ? opa : 16'd0;
  assign pcu243_operand_b  = task_valid_in && (tgt == 8'd243) ? opb : 16'd0;
  assign pcu244_start     = task_valid_in && (tgt == 8'd244);
  assign pcu244_opcode     = task_valid_in && (tgt == 8'd244) ? op  : 5'd0;
  assign pcu244_operand_a  = task_valid_in && (tgt == 8'd244) ? opa : 16'd0;
  assign pcu244_operand_b  = task_valid_in && (tgt == 8'd244) ? opb : 16'd0;
  assign pcu245_start     = task_valid_in && (tgt == 8'd245);
  assign pcu245_opcode     = task_valid_in && (tgt == 8'd245) ? op  : 5'd0;
  assign pcu245_operand_a  = task_valid_in && (tgt == 8'd245) ? opa : 16'd0;
  assign pcu245_operand_b  = task_valid_in && (tgt == 8'd245) ? opb : 16'd0;
  assign pcu246_start     = task_valid_in && (tgt == 8'd246);
  assign pcu246_opcode     = task_valid_in && (tgt == 8'd246) ? op  : 5'd0;
  assign pcu246_operand_a  = task_valid_in && (tgt == 8'd246) ? opa : 16'd0;
  assign pcu246_operand_b  = task_valid_in && (tgt == 8'd246) ? opb : 16'd0;
  assign pcu247_start     = task_valid_in && (tgt == 8'd247);
  assign pcu247_opcode     = task_valid_in && (tgt == 8'd247) ? op  : 5'd0;
  assign pcu247_operand_a  = task_valid_in && (tgt == 8'd247) ? opa : 16'd0;
  assign pcu247_operand_b  = task_valid_in && (tgt == 8'd247) ? opb : 16'd0;
  assign pcu248_start     = task_valid_in && (tgt == 8'd248);
  assign pcu248_opcode     = task_valid_in && (tgt == 8'd248) ? op  : 5'd0;
  assign pcu248_operand_a  = task_valid_in && (tgt == 8'd248) ? opa : 16'd0;
  assign pcu248_operand_b  = task_valid_in && (tgt == 8'd248) ? opb : 16'd0;
  assign pcu249_start     = task_valid_in && (tgt == 8'd249);
  assign pcu249_opcode     = task_valid_in && (tgt == 8'd249) ? op  : 5'd0;
  assign pcu249_operand_a  = task_valid_in && (tgt == 8'd249) ? opa : 16'd0;
  assign pcu249_operand_b  = task_valid_in && (tgt == 8'd249) ? opb : 16'd0;
  assign pcu250_start     = task_valid_in && (tgt == 8'd250);
  assign pcu250_opcode     = task_valid_in && (tgt == 8'd250) ? op  : 5'd0;
  assign pcu250_operand_a  = task_valid_in && (tgt == 8'd250) ? opa : 16'd0;
  assign pcu250_operand_b  = task_valid_in && (tgt == 8'd250) ? opb : 16'd0;
  assign pcu251_start     = task_valid_in && (tgt == 8'd251);
  assign pcu251_opcode     = task_valid_in && (tgt == 8'd251) ? op  : 5'd0;
  assign pcu251_operand_a  = task_valid_in && (tgt == 8'd251) ? opa : 16'd0;
  assign pcu251_operand_b  = task_valid_in && (tgt == 8'd251) ? opb : 16'd0;
  assign pcu252_start     = task_valid_in && (tgt == 8'd252);
  assign pcu252_opcode     = task_valid_in && (tgt == 8'd252) ? op  : 5'd0;
  assign pcu252_operand_a  = task_valid_in && (tgt == 8'd252) ? opa : 16'd0;
  assign pcu252_operand_b  = task_valid_in && (tgt == 8'd252) ? opb : 16'd0;
  assign pcu253_start     = task_valid_in && (tgt == 8'd253);
  assign pcu253_opcode     = task_valid_in && (tgt == 8'd253) ? op  : 5'd0;
  assign pcu253_operand_a  = task_valid_in && (tgt == 8'd253) ? opa : 16'd0;
  assign pcu253_operand_b  = task_valid_in && (tgt == 8'd253) ? opb : 16'd0;
  assign pcu254_start     = task_valid_in && (tgt == 8'd254);
  assign pcu254_opcode     = task_valid_in && (tgt == 8'd254) ? op  : 5'd0;
  assign pcu254_operand_a  = task_valid_in && (tgt == 8'd254) ? opa : 16'd0;
  assign pcu254_operand_b  = task_valid_in && (tgt == 8'd254) ? opb : 16'd0;
  assign pcu255_start     = task_valid_in && (tgt == 8'd255);
  assign pcu255_opcode     = task_valid_in && (tgt == 8'd255) ? op  : 5'd0;
  assign pcu255_operand_a  = task_valid_in && (tgt == 8'd255) ? opa : 16'd0;
  assign pcu255_operand_b  = task_valid_in && (tgt == 8'd255) ? opb : 16'd0;

endmodule : pcu_dispatcher