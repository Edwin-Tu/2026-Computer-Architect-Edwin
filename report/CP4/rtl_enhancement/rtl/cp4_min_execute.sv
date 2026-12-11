`timescale 1ns/1ps
`default_nettype none

module cp4_min_execute (
    input  logic        valid,
    input  logic [31:0] instr,
    input  logic [31:0] operand_a,
    input  logic [31:0] operand_b,
    input  logic [31:0] pc,
    output logic        supported,
    output logic [4:0]  rs1,
    output logic [4:0]  rs2,
    output logic [4:0]  rd,
    output logic [1:0]  alu_op,
    output logic [1:0]  alu_control,
    output logic        reg_write,
    output logic        alu_src,
    output logic [1:0]  result_src,
    output logic        mem_read,
    output logic        mem_write,
    output logic        branch,
    output logic        jump,
    output logic        pc_src,
    output logic        signed_lt,
    output logic [31:0] wb_data,
    output logic        wb_enable,
    output logic [31:0] pc_plus4
);
    localparam logic [31:0] DECODE_MASK = 32'hfe00_707f;
    // This tuple is reserved for historical MIN in this subsystem.
    // Official THRESHOLD uses the same tuple and cannot coexist here.
    localparam logic [31:0] HISTORICAL_MIN = 32'h0000_000b;
    localparam logic [31:0] RV32I_ADD = 32'h0000_0033;
    localparam logic [31:0] RV32I_SLT = 32'h0000_2033;

    localparam logic [1:0] OP_NONE = 2'b00, OP_R_TYPE = 2'b01, OP_CUSTOM_MIN = 2'b10;
    localparam logic [1:0] CTRL_NONE = 2'b00, CTRL_ADD = 2'b01,
                           CTRL_SLT = 2'b10, CTRL_MIN = 2'b11;

    logic [31:0] difference;
    logic        subtraction_overflow;
    logic [31:0] min_value;
    logic [31:0] slt_value;

    assign {rs2, rs1} = instr[24:15];
    assign rd = instr[11:7];

    always_comb begin
        alu_op = OP_NONE;
        alu_control = CTRL_NONE;
        case (instr & DECODE_MASK)
            HISTORICAL_MIN: begin
                alu_op = OP_CUSTOM_MIN;
                alu_control = CTRL_MIN;
            end
            RV32I_ADD: begin
                alu_op = OP_R_TYPE;
                alu_control = CTRL_ADD;
            end
            RV32I_SLT: begin
                alu_op = OP_R_TYPE;
                alu_control = CTRL_SLT;
            end
            default: begin
                // Leave the instruction unsupported.
            end
        endcase
    end

    // Adapted from the provenance-approved min_a signed LT logic.
    assign difference = operand_a - operand_b;
    assign subtraction_overflow = (operand_a[31] ^ operand_b[31])
                                & (difference[31] ^ operand_a[31]);
    assign signed_lt = difference[31] ^ subtraction_overflow;
    assign min_value = signed_lt ? operand_a : operand_b;
    assign slt_value = {31'b0, signed_lt};

    always_comb begin
        case (alu_control)
            CTRL_ADD: wb_data = operand_a + operand_b;
            CTRL_SLT: wb_data = slt_value;
            CTRL_MIN: wb_data = min_value;
            default:  wb_data = 32'b0;
        endcase
    end

    assign supported = alu_control != CTRL_NONE;
    assign reg_write = supported;
    // reg_write is decoded intent; wb_enable is permission to commit.
    assign wb_enable = valid && reg_write && (rd != 5'd0);
    assign {alu_src, result_src, mem_read, mem_write, branch, jump, pc_src} = 8'b0;
    assign pc_plus4 = pc + 32'd4;
endmodule

`default_nettype wire

