// pcu_collector — Global Result Collector
// ID-based query interface for 256 PCUs
`timescale 1ns/1ps

module pcu_collector (
  input  wire                       clk,
  input  wire                       rst_n,
  input  wire [7:0] query_pcu_id,
  output wire  [31:0]                query_result,
  output wire                       query_valid,
  output wire [8:0]   done_count,
  input  wire                       pcu000_done,
  input  wire [31:0] pcu000_result,
  input  wire                       pcu001_done,
  input  wire [31:0] pcu001_result,
  input  wire                       pcu002_done,
  input  wire [31:0] pcu002_result,
  input  wire                       pcu003_done,
  input  wire [31:0] pcu003_result,
  input  wire                       pcu004_done,
  input  wire [31:0] pcu004_result,
  input  wire                       pcu005_done,
  input  wire [31:0] pcu005_result,
  input  wire                       pcu006_done,
  input  wire [31:0] pcu006_result,
  input  wire                       pcu007_done,
  input  wire [31:0] pcu007_result,
  input  wire                       pcu008_done,
  input  wire [31:0] pcu008_result,
  input  wire                       pcu009_done,
  input  wire [31:0] pcu009_result,
  input  wire                       pcu010_done,
  input  wire [31:0] pcu010_result,
  input  wire                       pcu011_done,
  input  wire [31:0] pcu011_result,
  input  wire                       pcu012_done,
  input  wire [31:0] pcu012_result,
  input  wire                       pcu013_done,
  input  wire [31:0] pcu013_result,
  input  wire                       pcu014_done,
  input  wire [31:0] pcu014_result,
  input  wire                       pcu015_done,
  input  wire [31:0] pcu015_result,
  input  wire                       pcu016_done,
  input  wire [31:0] pcu016_result,
  input  wire                       pcu017_done,
  input  wire [31:0] pcu017_result,
  input  wire                       pcu018_done,
  input  wire [31:0] pcu018_result,
  input  wire                       pcu019_done,
  input  wire [31:0] pcu019_result,
  input  wire                       pcu020_done,
  input  wire [31:0] pcu020_result,
  input  wire                       pcu021_done,
  input  wire [31:0] pcu021_result,
  input  wire                       pcu022_done,
  input  wire [31:0] pcu022_result,
  input  wire                       pcu023_done,
  input  wire [31:0] pcu023_result,
  input  wire                       pcu024_done,
  input  wire [31:0] pcu024_result,
  input  wire                       pcu025_done,
  input  wire [31:0] pcu025_result,
  input  wire                       pcu026_done,
  input  wire [31:0] pcu026_result,
  input  wire                       pcu027_done,
  input  wire [31:0] pcu027_result,
  input  wire                       pcu028_done,
  input  wire [31:0] pcu028_result,
  input  wire                       pcu029_done,
  input  wire [31:0] pcu029_result,
  input  wire                       pcu030_done,
  input  wire [31:0] pcu030_result,
  input  wire                       pcu031_done,
  input  wire [31:0] pcu031_result,
  input  wire                       pcu032_done,
  input  wire [31:0] pcu032_result,
  input  wire                       pcu033_done,
  input  wire [31:0] pcu033_result,
  input  wire                       pcu034_done,
  input  wire [31:0] pcu034_result,
  input  wire                       pcu035_done,
  input  wire [31:0] pcu035_result,
  input  wire                       pcu036_done,
  input  wire [31:0] pcu036_result,
  input  wire                       pcu037_done,
  input  wire [31:0] pcu037_result,
  input  wire                       pcu038_done,
  input  wire [31:0] pcu038_result,
  input  wire                       pcu039_done,
  input  wire [31:0] pcu039_result,
  input  wire                       pcu040_done,
  input  wire [31:0] pcu040_result,
  input  wire                       pcu041_done,
  input  wire [31:0] pcu041_result,
  input  wire                       pcu042_done,
  input  wire [31:0] pcu042_result,
  input  wire                       pcu043_done,
  input  wire [31:0] pcu043_result,
  input  wire                       pcu044_done,
  input  wire [31:0] pcu044_result,
  input  wire                       pcu045_done,
  input  wire [31:0] pcu045_result,
  input  wire                       pcu046_done,
  input  wire [31:0] pcu046_result,
  input  wire                       pcu047_done,
  input  wire [31:0] pcu047_result,
  input  wire                       pcu048_done,
  input  wire [31:0] pcu048_result,
  input  wire                       pcu049_done,
  input  wire [31:0] pcu049_result,
  input  wire                       pcu050_done,
  input  wire [31:0] pcu050_result,
  input  wire                       pcu051_done,
  input  wire [31:0] pcu051_result,
  input  wire                       pcu052_done,
  input  wire [31:0] pcu052_result,
  input  wire                       pcu053_done,
  input  wire [31:0] pcu053_result,
  input  wire                       pcu054_done,
  input  wire [31:0] pcu054_result,
  input  wire                       pcu055_done,
  input  wire [31:0] pcu055_result,
  input  wire                       pcu056_done,
  input  wire [31:0] pcu056_result,
  input  wire                       pcu057_done,
  input  wire [31:0] pcu057_result,
  input  wire                       pcu058_done,
  input  wire [31:0] pcu058_result,
  input  wire                       pcu059_done,
  input  wire [31:0] pcu059_result,
  input  wire                       pcu060_done,
  input  wire [31:0] pcu060_result,
  input  wire                       pcu061_done,
  input  wire [31:0] pcu061_result,
  input  wire                       pcu062_done,
  input  wire [31:0] pcu062_result,
  input  wire                       pcu063_done,
  input  wire [31:0] pcu063_result,
  input  wire                       pcu064_done,
  input  wire [31:0] pcu064_result,
  input  wire                       pcu065_done,
  input  wire [31:0] pcu065_result,
  input  wire                       pcu066_done,
  input  wire [31:0] pcu066_result,
  input  wire                       pcu067_done,
  input  wire [31:0] pcu067_result,
  input  wire                       pcu068_done,
  input  wire [31:0] pcu068_result,
  input  wire                       pcu069_done,
  input  wire [31:0] pcu069_result,
  input  wire                       pcu070_done,
  input  wire [31:0] pcu070_result,
  input  wire                       pcu071_done,
  input  wire [31:0] pcu071_result,
  input  wire                       pcu072_done,
  input  wire [31:0] pcu072_result,
  input  wire                       pcu073_done,
  input  wire [31:0] pcu073_result,
  input  wire                       pcu074_done,
  input  wire [31:0] pcu074_result,
  input  wire                       pcu075_done,
  input  wire [31:0] pcu075_result,
  input  wire                       pcu076_done,
  input  wire [31:0] pcu076_result,
  input  wire                       pcu077_done,
  input  wire [31:0] pcu077_result,
  input  wire                       pcu078_done,
  input  wire [31:0] pcu078_result,
  input  wire                       pcu079_done,
  input  wire [31:0] pcu079_result,
  input  wire                       pcu080_done,
  input  wire [31:0] pcu080_result,
  input  wire                       pcu081_done,
  input  wire [31:0] pcu081_result,
  input  wire                       pcu082_done,
  input  wire [31:0] pcu082_result,
  input  wire                       pcu083_done,
  input  wire [31:0] pcu083_result,
  input  wire                       pcu084_done,
  input  wire [31:0] pcu084_result,
  input  wire                       pcu085_done,
  input  wire [31:0] pcu085_result,
  input  wire                       pcu086_done,
  input  wire [31:0] pcu086_result,
  input  wire                       pcu087_done,
  input  wire [31:0] pcu087_result,
  input  wire                       pcu088_done,
  input  wire [31:0] pcu088_result,
  input  wire                       pcu089_done,
  input  wire [31:0] pcu089_result,
  input  wire                       pcu090_done,
  input  wire [31:0] pcu090_result,
  input  wire                       pcu091_done,
  input  wire [31:0] pcu091_result,
  input  wire                       pcu092_done,
  input  wire [31:0] pcu092_result,
  input  wire                       pcu093_done,
  input  wire [31:0] pcu093_result,
  input  wire                       pcu094_done,
  input  wire [31:0] pcu094_result,
  input  wire                       pcu095_done,
  input  wire [31:0] pcu095_result,
  input  wire                       pcu096_done,
  input  wire [31:0] pcu096_result,
  input  wire                       pcu097_done,
  input  wire [31:0] pcu097_result,
  input  wire                       pcu098_done,
  input  wire [31:0] pcu098_result,
  input  wire                       pcu099_done,
  input  wire [31:0] pcu099_result,
  input  wire                       pcu100_done,
  input  wire [31:0] pcu100_result,
  input  wire                       pcu101_done,
  input  wire [31:0] pcu101_result,
  input  wire                       pcu102_done,
  input  wire [31:0] pcu102_result,
  input  wire                       pcu103_done,
  input  wire [31:0] pcu103_result,
  input  wire                       pcu104_done,
  input  wire [31:0] pcu104_result,
  input  wire                       pcu105_done,
  input  wire [31:0] pcu105_result,
  input  wire                       pcu106_done,
  input  wire [31:0] pcu106_result,
  input  wire                       pcu107_done,
  input  wire [31:0] pcu107_result,
  input  wire                       pcu108_done,
  input  wire [31:0] pcu108_result,
  input  wire                       pcu109_done,
  input  wire [31:0] pcu109_result,
  input  wire                       pcu110_done,
  input  wire [31:0] pcu110_result,
  input  wire                       pcu111_done,
  input  wire [31:0] pcu111_result,
  input  wire                       pcu112_done,
  input  wire [31:0] pcu112_result,
  input  wire                       pcu113_done,
  input  wire [31:0] pcu113_result,
  input  wire                       pcu114_done,
  input  wire [31:0] pcu114_result,
  input  wire                       pcu115_done,
  input  wire [31:0] pcu115_result,
  input  wire                       pcu116_done,
  input  wire [31:0] pcu116_result,
  input  wire                       pcu117_done,
  input  wire [31:0] pcu117_result,
  input  wire                       pcu118_done,
  input  wire [31:0] pcu118_result,
  input  wire                       pcu119_done,
  input  wire [31:0] pcu119_result,
  input  wire                       pcu120_done,
  input  wire [31:0] pcu120_result,
  input  wire                       pcu121_done,
  input  wire [31:0] pcu121_result,
  input  wire                       pcu122_done,
  input  wire [31:0] pcu122_result,
  input  wire                       pcu123_done,
  input  wire [31:0] pcu123_result,
  input  wire                       pcu124_done,
  input  wire [31:0] pcu124_result,
  input  wire                       pcu125_done,
  input  wire [31:0] pcu125_result,
  input  wire                       pcu126_done,
  input  wire [31:0] pcu126_result,
  input  wire                       pcu127_done,
  input  wire [31:0] pcu127_result,
  input  wire                       pcu128_done,
  input  wire [31:0] pcu128_result,
  input  wire                       pcu129_done,
  input  wire [31:0] pcu129_result,
  input  wire                       pcu130_done,
  input  wire [31:0] pcu130_result,
  input  wire                       pcu131_done,
  input  wire [31:0] pcu131_result,
  input  wire                       pcu132_done,
  input  wire [31:0] pcu132_result,
  input  wire                       pcu133_done,
  input  wire [31:0] pcu133_result,
  input  wire                       pcu134_done,
  input  wire [31:0] pcu134_result,
  input  wire                       pcu135_done,
  input  wire [31:0] pcu135_result,
  input  wire                       pcu136_done,
  input  wire [31:0] pcu136_result,
  input  wire                       pcu137_done,
  input  wire [31:0] pcu137_result,
  input  wire                       pcu138_done,
  input  wire [31:0] pcu138_result,
  input  wire                       pcu139_done,
  input  wire [31:0] pcu139_result,
  input  wire                       pcu140_done,
  input  wire [31:0] pcu140_result,
  input  wire                       pcu141_done,
  input  wire [31:0] pcu141_result,
  input  wire                       pcu142_done,
  input  wire [31:0] pcu142_result,
  input  wire                       pcu143_done,
  input  wire [31:0] pcu143_result,
  input  wire                       pcu144_done,
  input  wire [31:0] pcu144_result,
  input  wire                       pcu145_done,
  input  wire [31:0] pcu145_result,
  input  wire                       pcu146_done,
  input  wire [31:0] pcu146_result,
  input  wire                       pcu147_done,
  input  wire [31:0] pcu147_result,
  input  wire                       pcu148_done,
  input  wire [31:0] pcu148_result,
  input  wire                       pcu149_done,
  input  wire [31:0] pcu149_result,
  input  wire                       pcu150_done,
  input  wire [31:0] pcu150_result,
  input  wire                       pcu151_done,
  input  wire [31:0] pcu151_result,
  input  wire                       pcu152_done,
  input  wire [31:0] pcu152_result,
  input  wire                       pcu153_done,
  input  wire [31:0] pcu153_result,
  input  wire                       pcu154_done,
  input  wire [31:0] pcu154_result,
  input  wire                       pcu155_done,
  input  wire [31:0] pcu155_result,
  input  wire                       pcu156_done,
  input  wire [31:0] pcu156_result,
  input  wire                       pcu157_done,
  input  wire [31:0] pcu157_result,
  input  wire                       pcu158_done,
  input  wire [31:0] pcu158_result,
  input  wire                       pcu159_done,
  input  wire [31:0] pcu159_result,
  input  wire                       pcu160_done,
  input  wire [31:0] pcu160_result,
  input  wire                       pcu161_done,
  input  wire [31:0] pcu161_result,
  input  wire                       pcu162_done,
  input  wire [31:0] pcu162_result,
  input  wire                       pcu163_done,
  input  wire [31:0] pcu163_result,
  input  wire                       pcu164_done,
  input  wire [31:0] pcu164_result,
  input  wire                       pcu165_done,
  input  wire [31:0] pcu165_result,
  input  wire                       pcu166_done,
  input  wire [31:0] pcu166_result,
  input  wire                       pcu167_done,
  input  wire [31:0] pcu167_result,
  input  wire                       pcu168_done,
  input  wire [31:0] pcu168_result,
  input  wire                       pcu169_done,
  input  wire [31:0] pcu169_result,
  input  wire                       pcu170_done,
  input  wire [31:0] pcu170_result,
  input  wire                       pcu171_done,
  input  wire [31:0] pcu171_result,
  input  wire                       pcu172_done,
  input  wire [31:0] pcu172_result,
  input  wire                       pcu173_done,
  input  wire [31:0] pcu173_result,
  input  wire                       pcu174_done,
  input  wire [31:0] pcu174_result,
  input  wire                       pcu175_done,
  input  wire [31:0] pcu175_result,
  input  wire                       pcu176_done,
  input  wire [31:0] pcu176_result,
  input  wire                       pcu177_done,
  input  wire [31:0] pcu177_result,
  input  wire                       pcu178_done,
  input  wire [31:0] pcu178_result,
  input  wire                       pcu179_done,
  input  wire [31:0] pcu179_result,
  input  wire                       pcu180_done,
  input  wire [31:0] pcu180_result,
  input  wire                       pcu181_done,
  input  wire [31:0] pcu181_result,
  input  wire                       pcu182_done,
  input  wire [31:0] pcu182_result,
  input  wire                       pcu183_done,
  input  wire [31:0] pcu183_result,
  input  wire                       pcu184_done,
  input  wire [31:0] pcu184_result,
  input  wire                       pcu185_done,
  input  wire [31:0] pcu185_result,
  input  wire                       pcu186_done,
  input  wire [31:0] pcu186_result,
  input  wire                       pcu187_done,
  input  wire [31:0] pcu187_result,
  input  wire                       pcu188_done,
  input  wire [31:0] pcu188_result,
  input  wire                       pcu189_done,
  input  wire [31:0] pcu189_result,
  input  wire                       pcu190_done,
  input  wire [31:0] pcu190_result,
  input  wire                       pcu191_done,
  input  wire [31:0] pcu191_result,
  input  wire                       pcu192_done,
  input  wire [31:0] pcu192_result,
  input  wire                       pcu193_done,
  input  wire [31:0] pcu193_result,
  input  wire                       pcu194_done,
  input  wire [31:0] pcu194_result,
  input  wire                       pcu195_done,
  input  wire [31:0] pcu195_result,
  input  wire                       pcu196_done,
  input  wire [31:0] pcu196_result,
  input  wire                       pcu197_done,
  input  wire [31:0] pcu197_result,
  input  wire                       pcu198_done,
  input  wire [31:0] pcu198_result,
  input  wire                       pcu199_done,
  input  wire [31:0] pcu199_result,
  input  wire                       pcu200_done,
  input  wire [31:0] pcu200_result,
  input  wire                       pcu201_done,
  input  wire [31:0] pcu201_result,
  input  wire                       pcu202_done,
  input  wire [31:0] pcu202_result,
  input  wire                       pcu203_done,
  input  wire [31:0] pcu203_result,
  input  wire                       pcu204_done,
  input  wire [31:0] pcu204_result,
  input  wire                       pcu205_done,
  input  wire [31:0] pcu205_result,
  input  wire                       pcu206_done,
  input  wire [31:0] pcu206_result,
  input  wire                       pcu207_done,
  input  wire [31:0] pcu207_result,
  input  wire                       pcu208_done,
  input  wire [31:0] pcu208_result,
  input  wire                       pcu209_done,
  input  wire [31:0] pcu209_result,
  input  wire                       pcu210_done,
  input  wire [31:0] pcu210_result,
  input  wire                       pcu211_done,
  input  wire [31:0] pcu211_result,
  input  wire                       pcu212_done,
  input  wire [31:0] pcu212_result,
  input  wire                       pcu213_done,
  input  wire [31:0] pcu213_result,
  input  wire                       pcu214_done,
  input  wire [31:0] pcu214_result,
  input  wire                       pcu215_done,
  input  wire [31:0] pcu215_result,
  input  wire                       pcu216_done,
  input  wire [31:0] pcu216_result,
  input  wire                       pcu217_done,
  input  wire [31:0] pcu217_result,
  input  wire                       pcu218_done,
  input  wire [31:0] pcu218_result,
  input  wire                       pcu219_done,
  input  wire [31:0] pcu219_result,
  input  wire                       pcu220_done,
  input  wire [31:0] pcu220_result,
  input  wire                       pcu221_done,
  input  wire [31:0] pcu221_result,
  input  wire                       pcu222_done,
  input  wire [31:0] pcu222_result,
  input  wire                       pcu223_done,
  input  wire [31:0] pcu223_result,
  input  wire                       pcu224_done,
  input  wire [31:0] pcu224_result,
  input  wire                       pcu225_done,
  input  wire [31:0] pcu225_result,
  input  wire                       pcu226_done,
  input  wire [31:0] pcu226_result,
  input  wire                       pcu227_done,
  input  wire [31:0] pcu227_result,
  input  wire                       pcu228_done,
  input  wire [31:0] pcu228_result,
  input  wire                       pcu229_done,
  input  wire [31:0] pcu229_result,
  input  wire                       pcu230_done,
  input  wire [31:0] pcu230_result,
  input  wire                       pcu231_done,
  input  wire [31:0] pcu231_result,
  input  wire                       pcu232_done,
  input  wire [31:0] pcu232_result,
  input  wire                       pcu233_done,
  input  wire [31:0] pcu233_result,
  input  wire                       pcu234_done,
  input  wire [31:0] pcu234_result,
  input  wire                       pcu235_done,
  input  wire [31:0] pcu235_result,
  input  wire                       pcu236_done,
  input  wire [31:0] pcu236_result,
  input  wire                       pcu237_done,
  input  wire [31:0] pcu237_result,
  input  wire                       pcu238_done,
  input  wire [31:0] pcu238_result,
  input  wire                       pcu239_done,
  input  wire [31:0] pcu239_result,
  input  wire                       pcu240_done,
  input  wire [31:0] pcu240_result,
  input  wire                       pcu241_done,
  input  wire [31:0] pcu241_result,
  input  wire                       pcu242_done,
  input  wire [31:0] pcu242_result,
  input  wire                       pcu243_done,
  input  wire [31:0] pcu243_result,
  input  wire                       pcu244_done,
  input  wire [31:0] pcu244_result,
  input  wire                       pcu245_done,
  input  wire [31:0] pcu245_result,
  input  wire                       pcu246_done,
  input  wire [31:0] pcu246_result,
  input  wire                       pcu247_done,
  input  wire [31:0] pcu247_result,
  input  wire                       pcu248_done,
  input  wire [31:0] pcu248_result,
  input  wire                       pcu249_done,
  input  wire [31:0] pcu249_result,
  input  wire                       pcu250_done,
  input  wire [31:0] pcu250_result,
  input  wire                       pcu251_done,
  input  wire [31:0] pcu251_result,
  input  wire                       pcu252_done,
  input  wire [31:0] pcu252_result,
  input  wire                       pcu253_done,
  input  wire [31:0] pcu253_result,
  input  wire                       pcu254_done,
  input  wire [31:0] pcu254_result,
  input  wire                       pcu255_done,
  input  wire [31:0] pcu255_result
);

  // 内部 reg 声明 (与端口对应的实现)
  reg  [31:0] query_result_r;
  reg  [8:0]  done_count_r;

  // ---- 结果选择 (mux 256→1 by query_pcu_id) ----
  always_comb begin
    case (1'b1)
      query_pcu_id == 8'd0: query_result_r = pcu000_result;
      query_pcu_id == 8'd1: query_result_r = pcu001_result;
      query_pcu_id == 8'd2: query_result_r = pcu002_result;
      query_pcu_id == 8'd3: query_result_r = pcu003_result;
      query_pcu_id == 8'd4: query_result_r = pcu004_result;
      query_pcu_id == 8'd5: query_result_r = pcu005_result;
      query_pcu_id == 8'd6: query_result_r = pcu006_result;
      query_pcu_id == 8'd7: query_result_r = pcu007_result;
      query_pcu_id == 8'd8: query_result_r = pcu008_result;
      query_pcu_id == 8'd9: query_result_r = pcu009_result;
      query_pcu_id == 8'd10: query_result_r = pcu010_result;
      query_pcu_id == 8'd11: query_result_r = pcu011_result;
      query_pcu_id == 8'd12: query_result_r = pcu012_result;
      query_pcu_id == 8'd13: query_result_r = pcu013_result;
      query_pcu_id == 8'd14: query_result_r = pcu014_result;
      query_pcu_id == 8'd15: query_result_r = pcu015_result;
      query_pcu_id == 8'd16: query_result_r = pcu016_result;
      query_pcu_id == 8'd17: query_result_r = pcu017_result;
      query_pcu_id == 8'd18: query_result_r = pcu018_result;
      query_pcu_id == 8'd19: query_result_r = pcu019_result;
      query_pcu_id == 8'd20: query_result_r = pcu020_result;
      query_pcu_id == 8'd21: query_result_r = pcu021_result;
      query_pcu_id == 8'd22: query_result_r = pcu022_result;
      query_pcu_id == 8'd23: query_result_r = pcu023_result;
      query_pcu_id == 8'd24: query_result_r = pcu024_result;
      query_pcu_id == 8'd25: query_result_r = pcu025_result;
      query_pcu_id == 8'd26: query_result_r = pcu026_result;
      query_pcu_id == 8'd27: query_result_r = pcu027_result;
      query_pcu_id == 8'd28: query_result_r = pcu028_result;
      query_pcu_id == 8'd29: query_result_r = pcu029_result;
      query_pcu_id == 8'd30: query_result_r = pcu030_result;
      query_pcu_id == 8'd31: query_result_r = pcu031_result;
      query_pcu_id == 8'd32: query_result_r = pcu032_result;
      query_pcu_id == 8'd33: query_result_r = pcu033_result;
      query_pcu_id == 8'd34: query_result_r = pcu034_result;
      query_pcu_id == 8'd35: query_result_r = pcu035_result;
      query_pcu_id == 8'd36: query_result_r = pcu036_result;
      query_pcu_id == 8'd37: query_result_r = pcu037_result;
      query_pcu_id == 8'd38: query_result_r = pcu038_result;
      query_pcu_id == 8'd39: query_result_r = pcu039_result;
      query_pcu_id == 8'd40: query_result_r = pcu040_result;
      query_pcu_id == 8'd41: query_result_r = pcu041_result;
      query_pcu_id == 8'd42: query_result_r = pcu042_result;
      query_pcu_id == 8'd43: query_result_r = pcu043_result;
      query_pcu_id == 8'd44: query_result_r = pcu044_result;
      query_pcu_id == 8'd45: query_result_r = pcu045_result;
      query_pcu_id == 8'd46: query_result_r = pcu046_result;
      query_pcu_id == 8'd47: query_result_r = pcu047_result;
      query_pcu_id == 8'd48: query_result_r = pcu048_result;
      query_pcu_id == 8'd49: query_result_r = pcu049_result;
      query_pcu_id == 8'd50: query_result_r = pcu050_result;
      query_pcu_id == 8'd51: query_result_r = pcu051_result;
      query_pcu_id == 8'd52: query_result_r = pcu052_result;
      query_pcu_id == 8'd53: query_result_r = pcu053_result;
      query_pcu_id == 8'd54: query_result_r = pcu054_result;
      query_pcu_id == 8'd55: query_result_r = pcu055_result;
      query_pcu_id == 8'd56: query_result_r = pcu056_result;
      query_pcu_id == 8'd57: query_result_r = pcu057_result;
      query_pcu_id == 8'd58: query_result_r = pcu058_result;
      query_pcu_id == 8'd59: query_result_r = pcu059_result;
      query_pcu_id == 8'd60: query_result_r = pcu060_result;
      query_pcu_id == 8'd61: query_result_r = pcu061_result;
      query_pcu_id == 8'd62: query_result_r = pcu062_result;
      query_pcu_id == 8'd63: query_result_r = pcu063_result;
      query_pcu_id == 8'd64: query_result_r = pcu064_result;
      query_pcu_id == 8'd65: query_result_r = pcu065_result;
      query_pcu_id == 8'd66: query_result_r = pcu066_result;
      query_pcu_id == 8'd67: query_result_r = pcu067_result;
      query_pcu_id == 8'd68: query_result_r = pcu068_result;
      query_pcu_id == 8'd69: query_result_r = pcu069_result;
      query_pcu_id == 8'd70: query_result_r = pcu070_result;
      query_pcu_id == 8'd71: query_result_r = pcu071_result;
      query_pcu_id == 8'd72: query_result_r = pcu072_result;
      query_pcu_id == 8'd73: query_result_r = pcu073_result;
      query_pcu_id == 8'd74: query_result_r = pcu074_result;
      query_pcu_id == 8'd75: query_result_r = pcu075_result;
      query_pcu_id == 8'd76: query_result_r = pcu076_result;
      query_pcu_id == 8'd77: query_result_r = pcu077_result;
      query_pcu_id == 8'd78: query_result_r = pcu078_result;
      query_pcu_id == 8'd79: query_result_r = pcu079_result;
      query_pcu_id == 8'd80: query_result_r = pcu080_result;
      query_pcu_id == 8'd81: query_result_r = pcu081_result;
      query_pcu_id == 8'd82: query_result_r = pcu082_result;
      query_pcu_id == 8'd83: query_result_r = pcu083_result;
      query_pcu_id == 8'd84: query_result_r = pcu084_result;
      query_pcu_id == 8'd85: query_result_r = pcu085_result;
      query_pcu_id == 8'd86: query_result_r = pcu086_result;
      query_pcu_id == 8'd87: query_result_r = pcu087_result;
      query_pcu_id == 8'd88: query_result_r = pcu088_result;
      query_pcu_id == 8'd89: query_result_r = pcu089_result;
      query_pcu_id == 8'd90: query_result_r = pcu090_result;
      query_pcu_id == 8'd91: query_result_r = pcu091_result;
      query_pcu_id == 8'd92: query_result_r = pcu092_result;
      query_pcu_id == 8'd93: query_result_r = pcu093_result;
      query_pcu_id == 8'd94: query_result_r = pcu094_result;
      query_pcu_id == 8'd95: query_result_r = pcu095_result;
      query_pcu_id == 8'd96: query_result_r = pcu096_result;
      query_pcu_id == 8'd97: query_result_r = pcu097_result;
      query_pcu_id == 8'd98: query_result_r = pcu098_result;
      query_pcu_id == 8'd99: query_result_r = pcu099_result;
      query_pcu_id == 8'd100: query_result_r = pcu100_result;
      query_pcu_id == 8'd101: query_result_r = pcu101_result;
      query_pcu_id == 8'd102: query_result_r = pcu102_result;
      query_pcu_id == 8'd103: query_result_r = pcu103_result;
      query_pcu_id == 8'd104: query_result_r = pcu104_result;
      query_pcu_id == 8'd105: query_result_r = pcu105_result;
      query_pcu_id == 8'd106: query_result_r = pcu106_result;
      query_pcu_id == 8'd107: query_result_r = pcu107_result;
      query_pcu_id == 8'd108: query_result_r = pcu108_result;
      query_pcu_id == 8'd109: query_result_r = pcu109_result;
      query_pcu_id == 8'd110: query_result_r = pcu110_result;
      query_pcu_id == 8'd111: query_result_r = pcu111_result;
      query_pcu_id == 8'd112: query_result_r = pcu112_result;
      query_pcu_id == 8'd113: query_result_r = pcu113_result;
      query_pcu_id == 8'd114: query_result_r = pcu114_result;
      query_pcu_id == 8'd115: query_result_r = pcu115_result;
      query_pcu_id == 8'd116: query_result_r = pcu116_result;
      query_pcu_id == 8'd117: query_result_r = pcu117_result;
      query_pcu_id == 8'd118: query_result_r = pcu118_result;
      query_pcu_id == 8'd119: query_result_r = pcu119_result;
      query_pcu_id == 8'd120: query_result_r = pcu120_result;
      query_pcu_id == 8'd121: query_result_r = pcu121_result;
      query_pcu_id == 8'd122: query_result_r = pcu122_result;
      query_pcu_id == 8'd123: query_result_r = pcu123_result;
      query_pcu_id == 8'd124: query_result_r = pcu124_result;
      query_pcu_id == 8'd125: query_result_r = pcu125_result;
      query_pcu_id == 8'd126: query_result_r = pcu126_result;
      query_pcu_id == 8'd127: query_result_r = pcu127_result;
      query_pcu_id == 8'd128: query_result_r = pcu128_result;
      query_pcu_id == 8'd129: query_result_r = pcu129_result;
      query_pcu_id == 8'd130: query_result_r = pcu130_result;
      query_pcu_id == 8'd131: query_result_r = pcu131_result;
      query_pcu_id == 8'd132: query_result_r = pcu132_result;
      query_pcu_id == 8'd133: query_result_r = pcu133_result;
      query_pcu_id == 8'd134: query_result_r = pcu134_result;
      query_pcu_id == 8'd135: query_result_r = pcu135_result;
      query_pcu_id == 8'd136: query_result_r = pcu136_result;
      query_pcu_id == 8'd137: query_result_r = pcu137_result;
      query_pcu_id == 8'd138: query_result_r = pcu138_result;
      query_pcu_id == 8'd139: query_result_r = pcu139_result;
      query_pcu_id == 8'd140: query_result_r = pcu140_result;
      query_pcu_id == 8'd141: query_result_r = pcu141_result;
      query_pcu_id == 8'd142: query_result_r = pcu142_result;
      query_pcu_id == 8'd143: query_result_r = pcu143_result;
      query_pcu_id == 8'd144: query_result_r = pcu144_result;
      query_pcu_id == 8'd145: query_result_r = pcu145_result;
      query_pcu_id == 8'd146: query_result_r = pcu146_result;
      query_pcu_id == 8'd147: query_result_r = pcu147_result;
      query_pcu_id == 8'd148: query_result_r = pcu148_result;
      query_pcu_id == 8'd149: query_result_r = pcu149_result;
      query_pcu_id == 8'd150: query_result_r = pcu150_result;
      query_pcu_id == 8'd151: query_result_r = pcu151_result;
      query_pcu_id == 8'd152: query_result_r = pcu152_result;
      query_pcu_id == 8'd153: query_result_r = pcu153_result;
      query_pcu_id == 8'd154: query_result_r = pcu154_result;
      query_pcu_id == 8'd155: query_result_r = pcu155_result;
      query_pcu_id == 8'd156: query_result_r = pcu156_result;
      query_pcu_id == 8'd157: query_result_r = pcu157_result;
      query_pcu_id == 8'd158: query_result_r = pcu158_result;
      query_pcu_id == 8'd159: query_result_r = pcu159_result;
      query_pcu_id == 8'd160: query_result_r = pcu160_result;
      query_pcu_id == 8'd161: query_result_r = pcu161_result;
      query_pcu_id == 8'd162: query_result_r = pcu162_result;
      query_pcu_id == 8'd163: query_result_r = pcu163_result;
      query_pcu_id == 8'd164: query_result_r = pcu164_result;
      query_pcu_id == 8'd165: query_result_r = pcu165_result;
      query_pcu_id == 8'd166: query_result_r = pcu166_result;
      query_pcu_id == 8'd167: query_result_r = pcu167_result;
      query_pcu_id == 8'd168: query_result_r = pcu168_result;
      query_pcu_id == 8'd169: query_result_r = pcu169_result;
      query_pcu_id == 8'd170: query_result_r = pcu170_result;
      query_pcu_id == 8'd171: query_result_r = pcu171_result;
      query_pcu_id == 8'd172: query_result_r = pcu172_result;
      query_pcu_id == 8'd173: query_result_r = pcu173_result;
      query_pcu_id == 8'd174: query_result_r = pcu174_result;
      query_pcu_id == 8'd175: query_result_r = pcu175_result;
      query_pcu_id == 8'd176: query_result_r = pcu176_result;
      query_pcu_id == 8'd177: query_result_r = pcu177_result;
      query_pcu_id == 8'd178: query_result_r = pcu178_result;
      query_pcu_id == 8'd179: query_result_r = pcu179_result;
      query_pcu_id == 8'd180: query_result_r = pcu180_result;
      query_pcu_id == 8'd181: query_result_r = pcu181_result;
      query_pcu_id == 8'd182: query_result_r = pcu182_result;
      query_pcu_id == 8'd183: query_result_r = pcu183_result;
      query_pcu_id == 8'd184: query_result_r = pcu184_result;
      query_pcu_id == 8'd185: query_result_r = pcu185_result;
      query_pcu_id == 8'd186: query_result_r = pcu186_result;
      query_pcu_id == 8'd187: query_result_r = pcu187_result;
      query_pcu_id == 8'd188: query_result_r = pcu188_result;
      query_pcu_id == 8'd189: query_result_r = pcu189_result;
      query_pcu_id == 8'd190: query_result_r = pcu190_result;
      query_pcu_id == 8'd191: query_result_r = pcu191_result;
      query_pcu_id == 8'd192: query_result_r = pcu192_result;
      query_pcu_id == 8'd193: query_result_r = pcu193_result;
      query_pcu_id == 8'd194: query_result_r = pcu194_result;
      query_pcu_id == 8'd195: query_result_r = pcu195_result;
      query_pcu_id == 8'd196: query_result_r = pcu196_result;
      query_pcu_id == 8'd197: query_result_r = pcu197_result;
      query_pcu_id == 8'd198: query_result_r = pcu198_result;
      query_pcu_id == 8'd199: query_result_r = pcu199_result;
      query_pcu_id == 8'd200: query_result_r = pcu200_result;
      query_pcu_id == 8'd201: query_result_r = pcu201_result;
      query_pcu_id == 8'd202: query_result_r = pcu202_result;
      query_pcu_id == 8'd203: query_result_r = pcu203_result;
      query_pcu_id == 8'd204: query_result_r = pcu204_result;
      query_pcu_id == 8'd205: query_result_r = pcu205_result;
      query_pcu_id == 8'd206: query_result_r = pcu206_result;
      query_pcu_id == 8'd207: query_result_r = pcu207_result;
      query_pcu_id == 8'd208: query_result_r = pcu208_result;
      query_pcu_id == 8'd209: query_result_r = pcu209_result;
      query_pcu_id == 8'd210: query_result_r = pcu210_result;
      query_pcu_id == 8'd211: query_result_r = pcu211_result;
      query_pcu_id == 8'd212: query_result_r = pcu212_result;
      query_pcu_id == 8'd213: query_result_r = pcu213_result;
      query_pcu_id == 8'd214: query_result_r = pcu214_result;
      query_pcu_id == 8'd215: query_result_r = pcu215_result;
      query_pcu_id == 8'd216: query_result_r = pcu216_result;
      query_pcu_id == 8'd217: query_result_r = pcu217_result;
      query_pcu_id == 8'd218: query_result_r = pcu218_result;
      query_pcu_id == 8'd219: query_result_r = pcu219_result;
      query_pcu_id == 8'd220: query_result_r = pcu220_result;
      query_pcu_id == 8'd221: query_result_r = pcu221_result;
      query_pcu_id == 8'd222: query_result_r = pcu222_result;
      query_pcu_id == 8'd223: query_result_r = pcu223_result;
      query_pcu_id == 8'd224: query_result_r = pcu224_result;
      query_pcu_id == 8'd225: query_result_r = pcu225_result;
      query_pcu_id == 8'd226: query_result_r = pcu226_result;
      query_pcu_id == 8'd227: query_result_r = pcu227_result;
      query_pcu_id == 8'd228: query_result_r = pcu228_result;
      query_pcu_id == 8'd229: query_result_r = pcu229_result;
      query_pcu_id == 8'd230: query_result_r = pcu230_result;
      query_pcu_id == 8'd231: query_result_r = pcu231_result;
      query_pcu_id == 8'd232: query_result_r = pcu232_result;
      query_pcu_id == 8'd233: query_result_r = pcu233_result;
      query_pcu_id == 8'd234: query_result_r = pcu234_result;
      query_pcu_id == 8'd235: query_result_r = pcu235_result;
      query_pcu_id == 8'd236: query_result_r = pcu236_result;
      query_pcu_id == 8'd237: query_result_r = pcu237_result;
      query_pcu_id == 8'd238: query_result_r = pcu238_result;
      query_pcu_id == 8'd239: query_result_r = pcu239_result;
      query_pcu_id == 8'd240: query_result_r = pcu240_result;
      query_pcu_id == 8'd241: query_result_r = pcu241_result;
      query_pcu_id == 8'd242: query_result_r = pcu242_result;
      query_pcu_id == 8'd243: query_result_r = pcu243_result;
      query_pcu_id == 8'd244: query_result_r = pcu244_result;
      query_pcu_id == 8'd245: query_result_r = pcu245_result;
      query_pcu_id == 8'd246: query_result_r = pcu246_result;
      query_pcu_id == 8'd247: query_result_r = pcu247_result;
      query_pcu_id == 8'd248: query_result_r = pcu248_result;
      query_pcu_id == 8'd249: query_result_r = pcu249_result;
      query_pcu_id == 8'd250: query_result_r = pcu250_result;
      query_pcu_id == 8'd251: query_result_r = pcu251_result;
      query_pcu_id == 8'd252: query_result_r = pcu252_result;
      query_pcu_id == 8'd253: query_result_r = pcu253_result;
      query_pcu_id == 8'd254: query_result_r = pcu254_result;
      query_pcu_id == 8'd255: query_result_r = pcu255_result;
      default: query_result_r = 32'd0;
    endcase
  end
  assign query_result = query_result_r;

  // query_valid: 总是有效 (单周期读)
  assign query_valid = 1'b1;

  // ---- done_count 统计 ----
  wire [256:0] done_sum;
  assign done_sum = 
    pcu000_done
    + pcu001_done
    + pcu002_done
    + pcu003_done
    + pcu004_done
    + pcu005_done
    + pcu006_done
    + pcu007_done
    + pcu008_done
    + pcu009_done
    + pcu010_done
    + pcu011_done
    + pcu012_done
    + pcu013_done
    + pcu014_done
    + pcu015_done
    + pcu016_done
    + pcu017_done
    + pcu018_done
    + pcu019_done
    + pcu020_done
    + pcu021_done
    + pcu022_done
    + pcu023_done
    + pcu024_done
    + pcu025_done
    + pcu026_done
    + pcu027_done
    + pcu028_done
    + pcu029_done
    + pcu030_done
    + pcu031_done
    + pcu032_done
    + pcu033_done
    + pcu034_done
    + pcu035_done
    + pcu036_done
    + pcu037_done
    + pcu038_done
    + pcu039_done
    + pcu040_done
    + pcu041_done
    + pcu042_done
    + pcu043_done
    + pcu044_done
    + pcu045_done
    + pcu046_done
    + pcu047_done
    + pcu048_done
    + pcu049_done
    + pcu050_done
    + pcu051_done
    + pcu052_done
    + pcu053_done
    + pcu054_done
    + pcu055_done
    + pcu056_done
    + pcu057_done
    + pcu058_done
    + pcu059_done
    + pcu060_done
    + pcu061_done
    + pcu062_done
    + pcu063_done
    + pcu064_done
    + pcu065_done
    + pcu066_done
    + pcu067_done
    + pcu068_done
    + pcu069_done
    + pcu070_done
    + pcu071_done
    + pcu072_done
    + pcu073_done
    + pcu074_done
    + pcu075_done
    + pcu076_done
    + pcu077_done
    + pcu078_done
    + pcu079_done
    + pcu080_done
    + pcu081_done
    + pcu082_done
    + pcu083_done
    + pcu084_done
    + pcu085_done
    + pcu086_done
    + pcu087_done
    + pcu088_done
    + pcu089_done
    + pcu090_done
    + pcu091_done
    + pcu092_done
    + pcu093_done
    + pcu094_done
    + pcu095_done
    + pcu096_done
    + pcu097_done
    + pcu098_done
    + pcu099_done
    + pcu100_done
    + pcu101_done
    + pcu102_done
    + pcu103_done
    + pcu104_done
    + pcu105_done
    + pcu106_done
    + pcu107_done
    + pcu108_done
    + pcu109_done
    + pcu110_done
    + pcu111_done
    + pcu112_done
    + pcu113_done
    + pcu114_done
    + pcu115_done
    + pcu116_done
    + pcu117_done
    + pcu118_done
    + pcu119_done
    + pcu120_done
    + pcu121_done
    + pcu122_done
    + pcu123_done
    + pcu124_done
    + pcu125_done
    + pcu126_done
    + pcu127_done
    + pcu128_done
    + pcu129_done
    + pcu130_done
    + pcu131_done
    + pcu132_done
    + pcu133_done
    + pcu134_done
    + pcu135_done
    + pcu136_done
    + pcu137_done
    + pcu138_done
    + pcu139_done
    + pcu140_done
    + pcu141_done
    + pcu142_done
    + pcu143_done
    + pcu144_done
    + pcu145_done
    + pcu146_done
    + pcu147_done
    + pcu148_done
    + pcu149_done
    + pcu150_done
    + pcu151_done
    + pcu152_done
    + pcu153_done
    + pcu154_done
    + pcu155_done
    + pcu156_done
    + pcu157_done
    + pcu158_done
    + pcu159_done
    + pcu160_done
    + pcu161_done
    + pcu162_done
    + pcu163_done
    + pcu164_done
    + pcu165_done
    + pcu166_done
    + pcu167_done
    + pcu168_done
    + pcu169_done
    + pcu170_done
    + pcu171_done
    + pcu172_done
    + pcu173_done
    + pcu174_done
    + pcu175_done
    + pcu176_done
    + pcu177_done
    + pcu178_done
    + pcu179_done
    + pcu180_done
    + pcu181_done
    + pcu182_done
    + pcu183_done
    + pcu184_done
    + pcu185_done
    + pcu186_done
    + pcu187_done
    + pcu188_done
    + pcu189_done
    + pcu190_done
    + pcu191_done
    + pcu192_done
    + pcu193_done
    + pcu194_done
    + pcu195_done
    + pcu196_done
    + pcu197_done
    + pcu198_done
    + pcu199_done
    + pcu200_done
    + pcu201_done
    + pcu202_done
    + pcu203_done
    + pcu204_done
    + pcu205_done
    + pcu206_done
    + pcu207_done
    + pcu208_done
    + pcu209_done
    + pcu210_done
    + pcu211_done
    + pcu212_done
    + pcu213_done
    + pcu214_done
    + pcu215_done
    + pcu216_done
    + pcu217_done
    + pcu218_done
    + pcu219_done
    + pcu220_done
    + pcu221_done
    + pcu222_done
    + pcu223_done
    + pcu224_done
    + pcu225_done
    + pcu226_done
    + pcu227_done
    + pcu228_done
    + pcu229_done
    + pcu230_done
    + pcu231_done
    + pcu232_done
    + pcu233_done
    + pcu234_done
    + pcu235_done
    + pcu236_done
    + pcu237_done
    + pcu238_done
    + pcu239_done
    + pcu240_done
    + pcu241_done
    + pcu242_done
    + pcu243_done
    + pcu244_done
    + pcu245_done
    + pcu246_done
    + pcu247_done
    + pcu248_done
    + pcu249_done
    + pcu250_done
    + pcu251_done
    + pcu252_done
    + pcu253_done
    + pcu254_done
    + pcu255_done
    ;

  always_ff @(posedge clk or negedge rst_n) begin
    if (!rst_n) begin
      done_count_r <= 0;
    end else begin
      done_count_r <= done_count_r + done_sum;
    end
  end
  assign done_count = done_count_r;

endmodule : pcu_collector