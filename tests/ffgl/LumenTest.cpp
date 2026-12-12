// Lumen Test: an FFGL 2 mixer of our own, for the FFGL host's tests (tests/test_lumensynth_ffgl.py).
// It covers what Magic Moire Studio's plugins don't:
//   - a mixer with two inputs: Mix blends input 1 to input 2, times Gain;
//   - every parameter type the host maps (scoobiekw/MagicLumenSynth#175's table), and a group;
//   - failing on purpose: Fail mode FF_FAIL returns FF_FAIL from drawing, Crash writes to address 0
//     (an access violation inside the plugin);
//   - changing its own parameters: firing Change sets Gain to 4 (a value event), hides Steps,
//     renames Pos X to "Across" and replaces Shape's elements with Ring and Line;
//   - stopping the host hard, as an abort or fail-fast does (scoobiekw/MagicLumenSynth#210): with
//     the environment variable LUMEN_TEST_ABORT set to "instantiate" it ends the process as an
//     instance starts (InitGL), with "draw" as it draws. It calls TerminateProcess (with
//     __fastfail's exit code) rather than abort() itself, which would report to Windows Error
//     Reporting and could hold a dialog open on a test machine; to the host it is the same;
//   - Leak GL leaves the GL state changed after drawing (blend, viewport, program, framebuffer,
//     clear colour, texture unit), which must never reach any other module.
// Show colour draws Tint (straight alpha, as given) instead of the mix, so a test can check the
// colour conversions. Reading Fire (FF_GET_PARAMETER) gives how many times it has fired.
#include <FFGLSDK.h>
#include <string>
#include <cmath>
#include <cstdlib>
#include <cstring>
#ifdef _WIN32
#include <windows.h>
#endif

using namespace ffglex;

enum : FFUInt32
{
	P_MIX, P_GAIN, P_STEPS, P_SHOW, P_FIRE, P_SHAPE,
	P_TINT_R, P_TINT_G, P_TINT_B, P_TINT_A,
	P_GLOW_H, P_GLOW_S, P_GLOW_B,
	P_POS_X, P_POS_Y, P_CAPTION, P_FILE, P_SPECTRUM, P_LONE_RED, P_FAIL, P_CHANGE, P_LEAK,
	P_COUNT
};

static const char* kVertex = R"(#version 410 core
uniform vec2 maxUV0;
uniform vec2 maxUV1;
layout( location = 0 ) in vec4 vPosition;
layout( location = 1 ) in vec2 vUV;
out vec2 uv0;
out vec2 uv1;
void main()
{
	gl_Position = vPosition;
	uv0 = vUV * maxUV0;
	uv1 = vUV * maxUV1;
}
)";

static const char* kFragment = R"(#version 410 core
uniform sampler2D input0;
uniform sampler2D input1;
uniform float mixAmount;
uniform float gain;
uniform int showColour;
uniform vec4 tint;
in vec2 uv0;
in vec2 uv1;
out vec4 fragColor;
void main()
{
	if( showColour == 1 )
	{
		fragColor = tint;
		return;
	}
	vec4 a = texture( input0, uv0 );
	vec4 b = texture( input1, uv1 );
	vec4 c = mix( a, b, mixAmount );
	fragColor = vec4( clamp( c.rgb * gain, 0.0, 1.0 ), c.a );
}
)";

// Stop the host at once if LUMEN_TEST_ABORT is `when` (see the top of the file).
static void AbortIf( const char* when )
{
	const char* wanted = std::getenv( "LUMEN_TEST_ABORT" );
	if( !wanted || std::strcmp( wanted, when ) != 0 )
		return;
#ifdef _WIN32
	TerminateProcess( GetCurrentProcess(), 0xC0000409 );    // STATUS_STACK_BUFFER_OVERRUN, as __fastfail ends it
#endif
	std::abort();
}

class LumenTest : public CFFGLPlugin
{
public:
	LumenTest()
	{
		SetMinInputs( 2 );
		SetMaxInputs( 2 );
		values[ P_MIX ]      = 0.5f;
		values[ P_GAIN ]     = 1.0f;
		values[ P_STEPS ]    = 3.0f;
		values[ P_SHAPE ]    = 1.0f;
		values[ P_TINT_R ]   = 0.5f;
		values[ P_TINT_G ]   = 0.25f;
		values[ P_TINT_B ]   = 1.0f;
		values[ P_TINT_A ]   = 0.75f;
		values[ P_GLOW_H ]   = 0.5f;
		values[ P_GLOW_S ]   = 1.0f;
		values[ P_GLOW_B ]   = 1.0f;
		values[ P_POS_X ]    = 0.25f;
		values[ P_POS_Y ]    = 0.75f;
		values[ P_LONE_RED ] = 0.2f;

		SetParamInfof( P_MIX, "Mix", FF_TYPE_STANDARD );
		SetParamGroup( P_MIX, "Mixing" );
		SetParamInfo( P_GAIN, "Gain", FF_TYPE_STANDARD, 1.0f );
		SetParamRange( P_GAIN, -2.0f, 8.0f );
		SetParamGroup( P_GAIN, "Mixing" );
		SetParamInfo( P_STEPS, "Steps", FF_TYPE_INTEGER, 3.0f );
		SetParamRange( P_STEPS, 1.0f, 10.0f );
		SetParamInfo( P_SHOW, "Show colour", FF_TYPE_BOOLEAN, false );
		SetParamInfo( P_FIRE, "Fire", FF_TYPE_EVENT, false );
		SetOptionParamInfo( P_SHAPE, "Shape", 3, 1.0f );
		SetParamElementInfo( P_SHAPE, 0, "Circle", 0.0f );
		SetParamElementInfo( P_SHAPE, 1, "Square", 1.0f );
		SetParamElementInfo( P_SHAPE, 2, "Star", 2.0f );
		SetParamInfo( P_TINT_R, "Tint red", FF_TYPE_RED, 0.5f );
		SetParamInfo( P_TINT_G, "Tint green", FF_TYPE_GREEN, 0.25f );
		SetParamInfo( P_TINT_B, "Tint blue", FF_TYPE_BLUE, 1.0f );
		SetParamInfo( P_TINT_A, "Tint alpha", FF_TYPE_ALPHA, 0.75f );
		SetParamInfo( P_GLOW_H, "Glow", FF_TYPE_HUE, 0.5f );
		SetParamInfo( P_GLOW_S, "Glow saturation", FF_TYPE_SATURATION, 1.0f );
		SetParamInfo( P_GLOW_B, "Glow brightness", FF_TYPE_BRIGHTNESS, 1.0f );
		SetParamInfo( P_POS_X, "Pos X", FF_TYPE_XPOS, 0.25f );
		SetParamInfo( P_POS_Y, "Pos Y", FF_TYPE_YPOS, 0.75f );
		SetParamInfo( P_CAPTION, "Caption", FF_TYPE_TEXT, "hello" );
		SetFileParamInfo( P_FILE, "Picture file", { "png" }, "" );
		SetBufferParamInfo( P_SPECTRUM, "Spectrum", 16, FF_USAGE_FFT );
		SetParamInfo( P_LONE_RED, "Lone red", FF_TYPE_RED, 0.2f );
		SetOptionParamInfo( P_FAIL, "Fail mode", 3, 0.0f );
		SetParamElementInfo( P_FAIL, 0, "None", 0.0f );
		SetParamElementInfo( P_FAIL, 1, "FF_FAIL", 1.0f );
		SetParamElementInfo( P_FAIL, 2, "Crash", 2.0f );
		SetParamInfo( P_CHANGE, "Change", FF_TYPE_EVENT, false );
		SetParamInfo( P_LEAK, "Leak GL", FF_TYPE_BOOLEAN, false );
	}

	FFResult InitGL( const FFGLViewportStruct* vp ) override
	{
		AbortIf( "instantiate" );
		if( !shader.Compile( kVertex, kFragment ) || !quad.Initialise() )
		{
			DeInitGL();
			return FF_FAIL;
		}
		return CFFGLPlugin::InitGL( vp );
	}

	FFResult DeInitGL() override
	{
		shader.FreeGLResources();
		quad.Release();
		if( leakedFbo )
			glDeleteFramebuffers( 1, &leakedFbo );
		leakedFbo = 0;
		return FF_SUCCESS;
	}

	FFResult ProcessOpenGL( ProcessOpenGLStruct* pGL ) override
	{
		AbortIf( "draw" );
		int fail = (int)( values[ P_FAIL ] + 0.5f );
		if( fail == 1 )
			return FF_FAIL;
		if( fail == 2 )
		{
			volatile int* nowhere = nullptr;
			*nowhere = 1;
		}
		if( pGL->numInputTextures < 2 || !pGL->inputTextures[ 0 ] || !pGL->inputTextures[ 1 ] )
			return FF_FAIL;
		{
			ScopedShaderBinding shaderBinding( shader.GetGLID() );
			ScopedSamplerActivation sampler0( 0 );
			Scoped2DTextureBinding texture0( pGL->inputTextures[ 0 ]->Handle );
			ScopedSamplerActivation sampler1( 1 );
			Scoped2DTextureBinding texture1( pGL->inputTextures[ 1 ]->Handle );
			shader.Set( "input0", 0 );
			shader.Set( "input1", 1 );
			FFGLTexCoords m0 = GetMaxGLTexCoords( *pGL->inputTextures[ 0 ] );
			FFGLTexCoords m1 = GetMaxGLTexCoords( *pGL->inputTextures[ 1 ] );
			shader.Set( "maxUV0", m0.s, m0.t );
			shader.Set( "maxUV1", m1.s, m1.t );
			shader.Set( "mixAmount", values[ P_MIX ] );
			shader.Set( "gain", values[ P_GAIN ] );
			shader.Set( "showColour", values[ P_SHOW ] > 0.5f ? 1 : 0 );
			shader.Set( "tint", values[ P_TINT_R ], values[ P_TINT_G ], values[ P_TINT_B ], values[ P_TINT_A ] );
			quad.Draw();
		}
		if( values[ P_LEAK ] > 0.5f )
			Leak();
		return FF_SUCCESS;
	}

	FFResult SetFloatParameter( unsigned int index, float value ) override
	{
		if( index >= P_COUNT || index == P_CAPTION || index == P_FILE )
			return FF_FAIL;
		if( index == P_FIRE && value > 0.5f && values[ P_FIRE ] <= 0.5f )
			++fired;
		if( index == P_CHANGE && value > 0.5f && values[ P_CHANGE ] <= 0.5f )
			Change();
		values[ index ] = value;
		return FF_SUCCESS;
	}

	float GetFloatParameter( unsigned int index ) override
	{
		if( index == P_FIRE )
			return (float)fired;
		return index < P_COUNT ? values[ index ] : 0.0f;
	}

	FFResult SetTextParameter( unsigned int index, const char* value ) override
	{
		if( index == P_CAPTION )
			caption = value ? value : "";
		else if( index == P_FILE )
			file = value ? value : "";
		else
			return FF_FAIL;
		return FF_SUCCESS;
	}

	char* GetTextParameter( unsigned int index ) override
	{
		if( index == P_CAPTION )
			return const_cast< char* >( caption.c_str() );
		if( index == P_FILE )
			return const_cast< char* >( file.c_str() );
		return (char*)FF_FAIL;
	}

private:
	void Change()
	{
		values[ P_GAIN ] = 4.0f;
		RaiseParamEvent( P_GAIN, FF_EVENT_FLAG_VALUE );
		SetParamVisibility( P_STEPS, false, true );
		SetParamDisplayName( P_POS_X, "Across", true );
		SetParamElements( P_SHAPE, { "Ring", "Line" }, { 0.0f, 1.0f }, true );
	}

	void Leak()
	{
		glEnable( GL_BLEND );
		glBlendFunc( GL_ONE, GL_ONE );
		glViewport( 0, 0, 3, 3 );
		glClearColor( 1.0f, 0.0f, 1.0f, 1.0f );
		glUseProgram( shader.GetGLID() );
		glActiveTexture( GL_TEXTURE5 );
		if( !leakedFbo )
			glGenFramebuffers( 1, &leakedFbo );
		glBindFramebuffer( GL_FRAMEBUFFER, leakedFbo );
	}

	FFGLShader shader;
	FFGLScreenQuad quad;
	float values[ P_COUNT ] = {};
	int fired = 0;
	std::string caption = "hello";
	std::string file;
	GLuint leakedFbo = 0;
};

static CFFGLPluginInfo PluginInfo(
	PluginFactory< LumenTest >,
	"LTMX",                                  // unique id
	"Lumen Test",                            // name
	2, 1,                                    // FFGL API version
	1, 2,                                    // plugin version
	FF_MIXER,
	"A test plugin for MagicLumenSynth's FFGL host",
	"MagicLumenSynth tests (tests/ffgl)" );
