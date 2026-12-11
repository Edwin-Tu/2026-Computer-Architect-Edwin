`timescale 1ns/1ps
`default_nettype none

module tb_phase3;
    logic valid;
    logic [31:0] instr, operand_a, operand_b, pc;
    wire supported, reg_write, alu_src, mem_read, mem_write, branch, jump, pc_src;
    wire signed_lt, wb_enable;
    wire [4:0] rs1, rs2, rd;
    wire [1:0] alu_op, alu_control, result_src;
    wire [31:0] wb_data, pc_plus4;

    string input_path, vcd_path;
    reg [2047:0] line;
    integer fd, scanned, count = 0;
    wire [95:0] observed = {1'b0, supported, rs1, rs2, rd, alu_op, alu_control,
        reg_write, alu_src, result_src, mem_read, mem_write, branch, jump, pc_src,
        signed_lt, wb_data, wb_enable, pc_plus4};

    cp4_min_execute dut (.*);

    task automatic check_four_state;
        begin
            instr = 32'h00b5_050b;
            operand_a = 32'd3;
            operand_b = 32'd9;
            pc = 0;
            valid = 1;
            instr[0] = 1'bx;
            #1;
            if ({supported, reg_write, wb_enable, wb_data} !== 35'b0)
                $fatal(1, "X fixed opcode field did not reject");
            $display("FOUR fixed_opcode_x reject");
            instr = 32'h00b5_050b;
            instr[12] = 1'bz;
            #1;
            if ({supported, reg_write, wb_enable, wb_data} !== 35'b0)
                $fatal(1, "Z fixed funct3 field did not reject");
            $display("FOUR fixed_funct3_z reject");
            instr = 32'h00b5_050b;
            instr[19:15] = 5'bx;
            #1;
            if (rs1 !== 5'bx || wb_enable !== 1'b1 || wb_data !== 32'd3)
                $fatal(1, "X rs1 affected externally supplied data or decode");
            $display("FOUR rs1_x visible_index_known_write");
            instr = 32'h00b5_050b;
            instr[11:7] = 5'bx;
            #1;
            if (rd !== 5'bx || reg_write !== 1'b1 || wb_enable !== 1'bx)
                $fatal(1, "X rd did not propagate to enable");
            $display("FOUR rd_x propagate");
            instr = 32'h00b5_050b;
            valid = 1'bx;
            #1;
            if (reg_write !== 1'b1 || wb_enable !== 1'bx)
                $fatal(1, "X valid did not propagate on supported instruction");
            $display("FOUR valid_x_supported propagate");
            instr = 32'h00b5_250b;
            #1;
            if ({reg_write, wb_enable} !== 2'b00)
                $fatal(1, "Unsupported instruction not suppressed with X valid");
            $display("FOUR valid_x_unsupported suppress");
            instr = 32'h00b5_050b;
            valid = 0;
            operand_a = 32'bx;
            #1;
            if (signed_lt !== 1'bx || wb_enable !== 1'b0 || !$isunknown(wb_data))
                $fatal(1, "X operand/invalid qualification unexpected");
            $display("FOUR operand_x propagate_data_suppress_write");
        end
    endtask

    initial begin
        if ($test$plusargs("FOUR_STATE")) begin
            check_four_state();
            $display("FOUR_COUNT 7");
            $finish;
        end else begin
            if ($value$plusargs("VCD=%s", vcd_path)) begin
                $dumpfile(vcd_path);
                $dumpvars(1, tb_phase3);
                $dumpvars(1, dut);
            end
            if (!$value$plusargs("INPUT=%s", input_path)) $fatal(1, "Missing INPUT");
            fd = $fopen(input_path, "r");
            if (fd == 0) $fatal(1, "Could not open transaction file");
            while ($fgets(line, fd) != 0) begin
                scanned = $sscanf(line, "%h %h %h %h %h", valid, instr, operand_a, operand_b, pc);
                if (scanned != 5) $fatal(1, "Malformed transaction at %0d", count + 1);
                #1;
                count = count + 1;
                $display("ROW %0d %024h", count, observed);
            end
            $fclose(fd);
            if (count == 0) $fatal(1, "No transactions");
            $display("COUNT %0d", count);
            $finish;
        end
    end
endmodule

`default_nettype wire

