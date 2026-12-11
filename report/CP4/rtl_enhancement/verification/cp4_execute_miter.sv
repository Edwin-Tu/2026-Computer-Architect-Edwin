`timescale 1ns/1ps
`default_nettype none

module cp4_execute_miter (
    input  wire        valid,
    input  wire [31:0] instr, operand_a, operand_b, pc,
    output wire        correct
);
    wire supported, reg_write, alu_src, mem_read, mem_write, branch, jump, pc_src;
    wire signed_lt, wb_enable;
    wire [4:0] rs1, rs2, rd;
    wire [1:0] alu_op, alu_control, result_src;
    wire [31:0] wb_data, pc_plus4;
    wire ref_min = instr[31:25] == 0 && instr[14:12] == 0 && instr[6:0] == 7'b0001011;
    wire ref_add = instr[31:25] == 0 && instr[14:12] == 0 && instr[6:0] == 7'b0110011;
    wire ref_slt = instr[31:25] == 0 && instr[14:12] == 2 && instr[6:0] == 7'b0110011;
    wire ref_supported = ref_min || ref_add || ref_slt;
    wire ref_lt = $signed(operand_a) < $signed(operand_b);
    wire [1:0] ref_op = ref_min ? 2'd2 : (ref_add || ref_slt ? 2'd1 : 2'd0);
    wire [1:0] ref_control = ref_min ? 2'd3 : (ref_slt ? 2'd2 : (ref_add ? 2'd1 : 2'd0));
    wire [31:0] ref_min_value = ref_lt ? operand_a : operand_b;
    wire [31:0] ref_data = ref_min ? ref_min_value :
                          (ref_slt ? {31'b0, ref_lt} :
                          (ref_add ? operand_a + operand_b : 32'b0));

    cp4_min_execute dut (.*);

    assign correct = supported == ref_supported && reg_write == ref_supported
                  && rs1 == instr[19:15] && rs2 == instr[24:20] && rd == instr[11:7]
                  && alu_op == ref_op && alu_control == ref_control
                  && {alu_src, result_src, mem_read, mem_write, branch, jump, pc_src} == 8'b0
                  && signed_lt == ref_lt && wb_data == ref_data
                  && wb_enable == (valid && ref_supported && instr[11:7] != 5'd0)
                  && pc_plus4 == pc + 32'd4;
endmodule

`default_nettype wire

